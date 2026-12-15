"""Fuehrt Eintraege aus mehreren Dokumenten zusammen. Claude liefert die Fakten, die Regeln stehen hier."""
import hashlib
import json
import threading
from datetime import date, timedelta

import claude_client
import db

# Erhoehen, wenn sich die Anfrage an Claude aendert, damit neu berechnet wird.
RULES_VERSION = {"medikation": 4, "diagnosen": 2, "therapien": 1}

_locks = {art: threading.Lock() for art in RULES_VERSION}

_GRUND_NACH_ART = {
    "einmalig_oder_klinik": "Nur einmalige Gabe bzw. während eines Klinikaufenthalts",
    "bedarf": "Bedarfsmedikation",
    "abgesetzt_oder_ersetzt": "Abgesetzt oder ersetzt",
}
_STATUS = {"aktiv": "aktuell", "zustand_nach": "Z.n.", "verdacht": "Verdacht"}
_NICHT_ZUGEORDNET = "Bitte prüfen: nicht automatisch zugeordnet"


def _items(source):
    return {item["id"]: (item, doc) for doc in source for item in doc["eintraege"]}


def _covered_ids(entries):
    return {i for entry in entries for i in entry.get("ids", [])}


def _exclusion_reason(entry, today):
    stand = entry.get("stand") or "Datum unbekannt"
    if entry.get("art") in _GRUND_NACH_ART:
        return f"{_GRUND_NACH_ART[entry['art']]} (Stand {stand})"
    end = (entry.get("befristet_bis") or "").strip()
    if end and end < today.isoformat():
        return f"War befristet bis {end} (Stand {stand})"
    if not entry.get("im_neuesten_plan", True):
        return f"Fehlt im neuesten Medikationsplan (zuletzt {stand})"
    return None


def apply_medication_rules(entries, today, source=()):
    """Feste Regeln: was gehoert zur Dauermedikation, was nicht und warum."""
    result = {"dauermedikation": [], "nicht_uebernommen": []}
    seen = set()
    for entry in entries:
        key = str(entry.get("wirkstoff", "")).strip().lower()
        if key in seen:
            continue
        seen.add(key)

        reason = _exclusion_reason(entry, today)
        if reason:
            name = entry.get("medikament") or entry.get("wirkstoff")
            result["nicht_uebernommen"].append({"medikament": name, "grund": reason})
            continue

        entry = dict(entry)
        end = (entry.get("befristet_bis") or "").strip()
        if end:
            entry["anmerkung"] = " ".join(filter(None, [entry.get("anmerkung"), f"(befristet bis {end})"]))
        result["dauermedikation"].append(entry)

    covered = _covered_ids(entries)
    for item_id, (item, doc) in _items(source).items():
        if item_id not in covered:
            result["nicht_uebernommen"].append(
                {"medikament": item["medikament"], "grund": f"{_NICHT_ZUGEORDNET} ({doc['dokument']})"}
            )
    return result


def _icd_from_sources(icd, items):
    """Uebernimmt nur ICD-Codes, die wirklich in den Unterlagen stehen."""
    known = {str(i.get("icd_code") or "").strip().upper() for i in items}
    codes = [c.strip() for c in str(icd or "").split(",")]
    return ", ".join(c for c in codes if c and c.upper() in known)


def apply_diagnosis_rules(entries, source):
    items = _items(source)
    result = {"diagnosen": [], "nicht_uebernommen": []}
    covered = set()
    for entry in entries:
        ids = [i for i in entry.get("ids", []) if i in items and i not in covered]
        if not ids:
            continue  # ohne Beleg in den Unterlagen
        covered.update(ids)
        refs = [items[i] for i in ids]
        if entry.get("art") != "diagnose":
            reason = "Maßnahme bzw. Eingriff, keine Diagnose" if entry.get("art") == "massnahme" else "Keine Diagnose"
            result["nicht_uebernommen"].append({"diagnose": entry.get("diagnose"), "grund": reason})
            continue
        result["diagnosen"].append({
            "diagnose": entry.get("diagnose"),
            "icd_code": _icd_from_sources(entry.get("icd_code"), [item for item, _ in refs]),
            "datum": entry.get("datum"),
            "status": _STATUS.get(entry.get("status"), ""),
            "anmerkung": entry.get("anmerkung"),
            "quellen": sorted({doc["dokument"] for _, doc in refs}, reverse=True),
        })

    order = list(_STATUS.values())
    result["diagnosen"].sort(key=lambda d: order.index(d["status"]) if d["status"] in order else len(order))

    # Nichts darf verschwinden: nicht zugeordnete Eintraege erscheinen unveraendert.
    for item_id, (item, doc) in items.items():
        if item_id not in covered:
            result["diagnosen"].append({
                "diagnose": item["diagnose"], "icd_code": item.get("icd_code"), "datum": item.get("datum"),
                "status": "", "anmerkung": _NICHT_ZUGEORDNET, "quellen": [doc["dokument"]],
            })
    return result


_ART = {
    "eingriff": "Eingriff", "untersuchung": "Untersuchung", "behandlung": "Behandlung",
    "kontrolle": "Kontrolle", "empfehlung": "Empfehlung", "sonstiges": "Sonstiges",
}
_OFFEN = {"empfohlen": "empfohlen", "geplant": "geplant", "laufend": "laufend"}
_KEINE_THERAPIE = {
    "klinikroutine": "Routine während eines Klinikaufenthalts",
    "medikament": "Medikament, siehe Reiter Medikation",
}


def _german_date(value):
    """JJJJ-MM-TT, JJJJ-MM oder JJJJ -> TT.MM.JJJJ usw.; anderes bleibt unveraendert."""
    value = (value or "").strip()
    parts = value.split("-")
    if all(p.isdigit() for p in parts) and len(parts[0]) == 4:
        return ".".join(reversed(parts))
    return value


def apply_therapy_rules(entries, source, today):
    """Teilt in offene und durchgefuehrte Massnahmen; alles andere wird mit Grund ausgewiesen."""
    items = _items(source)
    result = {"offen": [], "durchgefuehrt": [], "nicht_uebernommen": []}
    one_year_ago = (today - timedelta(days=365)).isoformat()
    covered = set()
    done = []
    for entry in entries:
        ids = [i for i in entry.get("ids", []) if i in items and i not in covered]
        if not ids:
            continue  # ohne Beleg in den Unterlagen
        covered.update(ids)
        stand = (entry.get("stand") or "").strip()

        reason = _KEINE_THERAPIE.get(entry.get("art"))
        if not reason and entry.get("status") == "ueberholt":
            reason = "Durch neuere Unterlagen überholt"
        if reason:
            result["nicht_uebernommen"].append({"massnahme": entry.get("massnahme"), "grund": reason})
            continue

        row = {
            "massnahme": entry.get("massnahme"),
            "art": _ART.get(entry.get("art"), ""),
            "datum": _german_date(entry.get("datum")),
            "status": _OFFEN.get(entry.get("status"), "durchgeführt"),
            "anmerkung": entry.get("anmerkung") or "",
            "stand": _german_date(stand),
            "quellen": sorted({items[i][1]["dokument"] for i in ids}, reverse=True),
        }
        if entry.get("status") in _OFFEN:
            if stand and stand < one_year_ago:
                row["anmerkung"] = " ".join(
                    filter(None, ["Älter als 1 Jahr, bitte prüfen.", row["anmerkung"]])
                )
            result["offen"].append(row)
        else:
            done.append(((entry.get("datum") or stand), row))

    result["offen"].sort(key=lambda r: ".".join(reversed(r["stand"].split("."))), reverse=True)
    result["durchgefuehrt"] = [row for _, row in sorted(done, key=lambda d: d[0], reverse=True)]

    # Nichts darf verschwinden: nicht zugeordnete Eintraege erscheinen unveraendert.
    for item_id, (item, doc) in items.items():
        if item_id in covered:
            continue
        status = (item.get("status") or "").lower()
        key = "durchgefuehrt" if ("durchgef" in status or "abgeschlossen" in status) else "offen"
        result[key].append({
            "massnahme": item["massnahme"], "art": item.get("art"), "datum": item.get("datum"),
            "status": item.get("status"), "anmerkung": _NICHT_ZUGEORDNET, "stand": "",
            "quellen": [doc["dokument"]],
        })
    return result


def _fingerprint(art, source):
    key = f"{RULES_VERSION[art]}|{json.dumps(source, sort_keys=True)}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _cached_entries(art, source):
    cached = db.get_consolidation(art)
    if source and cached and cached[0] == _fingerprint(art, source):
        return cached[1]
    return None


def _entries(art):
    """(Eintraege, Unterlagen, Fehlertext). Claude wird nur gefragt, wenn sich die Unterlagen geaendert haben."""
    with _locks[art]:
        source = db.consolidation_source(art)
        if not source:
            return [], source, None
        entries = _cached_entries(art, source)
        if entries is not None:
            return entries, source, None
        try:
            entries = claude_client.consolidate(art, source)
        except Exception as exc:
            return None, source, str(exc)
        db.save_consolidation(art, _fingerprint(art, source), entries)
        return entries, source, None


def current_medication(today=None):
    today = today or date.today()
    entries, source, error = _entries("medikation")
    if error:
        # Lieber keine Liste als eine ungefilterte, die als Dauermedikation gelesen wird.
        result = apply_medication_rules([], today)
        result["error"] = f"Die Dauermedikation konnte nicht ermittelt werden: {error}"
        return result
    return apply_medication_rules(entries, today, source)


def current_diagnoses():
    entries, source, error = _entries("diagnosen")
    if error:
        result = apply_diagnosis_rules([], source)
        for d in result["diagnosen"]:
            d["anmerkung"] = ""
        result["error"] = f"Noch nicht zusammengeführt (Liste mit Wiederholungen): {error}"
        return result
    return apply_diagnosis_rules(entries, source)


def current_therapies(today=None):
    today = today or date.today()
    entries, source, error = _entries("therapien")
    if error:
        result = apply_therapy_rules([], source, today)
        for row in result["offen"] + result["durchgefuehrt"]:
            row["anmerkung"] = ""
        result["error"] = f"Noch nicht zusammengeführt (Liste mit Wiederholungen): {error}"
        return result
    return apply_therapy_rules(entries, source, today)


def cached_therapies(today=None):
    source = db.consolidation_source("therapien")
    entries = _cached_entries("therapien", source)
    if entries is None:
        return None
    result = apply_therapy_rules(entries, source, today or date.today())
    return result["offen"] + result["durchgefuehrt"]


def refresh_all():
    """Berechnet alle drei Listen gleichzeitig, damit die Reiter danach sofort aus dem Zwischenspeicher laden."""
    threads = [threading.Thread(target=fn) for fn in (current_diagnoses, current_medication, current_therapies)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


def cached_medication(today=None):
    """Aus dem Zwischenspeicher ohne API-Aufruf, sonst None."""
    source = db.consolidation_source("medikation")
    entries = _cached_entries("medikation", source)
    if entries is None:
        return None
    return apply_medication_rules(entries, today or date.today(), source)["dauermedikation"]


def cached_diagnoses():
    source = db.consolidation_source("diagnosen")
    entries = _cached_entries("diagnosen", source)
    return None if entries is None else apply_diagnosis_rules(entries, source)["diagnosen"]
