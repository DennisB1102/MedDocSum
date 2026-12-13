"""Fuehrt Eintraege aus mehreren Dokumenten zusammen. Claude liefert die Fakten, die Regeln stehen hier."""
import hashlib
import json
import threading
from datetime import date

import claude_client
import db

# Erhoehen, wenn sich die Anfrage an Claude aendert, damit neu berechnet wird.
RULES_VERSION = {"medikation": 4, "diagnosen": 2}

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
