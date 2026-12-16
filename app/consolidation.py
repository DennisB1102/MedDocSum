"""Fuehrt Eintraege aus mehreren Dokumenten zusammen. Claude liefert die Fakten, die Regeln stehen hier."""
import hashlib
import json
import threading
from datetime import date, timedelta

import claude_client
import db

# Erhoehen, wenn sich die Anfrage an Claude aendert, damit neu berechnet wird.
RULES_VERSION = {"medikation": 4, "diagnosen": 2, "therapien": 1, "dokumente": 1}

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


def _key(ids):
    """Stabiler Schluessel eines zusammengefuehrten Eintrags: die kleinste Quell-ID.
    Aendert sich der Wortlaut oder kommen Quellen hinzu, bleibt der Schluessel gleich."""
    return str(min(ids))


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
        entry["key"] = _key(entry["ids"]) if entry.get("ids") else ""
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
            "key": _key(ids),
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
                "key": str(item_id),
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
            "key": _key(ids),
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
            "key": str(item_id),
            "massnahme": item["massnahme"], "art": item.get("art"), "datum": item.get("datum"),
            "status": item.get("status"), "anmerkung": _NICHT_ZUGEORDNET, "stand": "",
            "quellen": [doc["dokument"]],
        })
    return result


SONSTIGE = "Sonstige Befunde"
DUPLIKATE = "Duplikate"


def _iso_date(value):
    value = (value or "").strip()
    return value if len(value) == 10 and value[4] == "-" and value[7] == "-" and value.replace("-", "").isdigit() else ""


def _short(text, limit=160):
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def apply_document_rules(entries, source, manual, duplicates=()):
    """Kategorie, Datum und Kurzfassung je Dokument. Von Hand gesetzte Kategorien haben Vorrang;
    Dokumente ohne gueltige Antwort der KI landen in 'Sonstige Befunde', keines geht verloren."""
    if isinstance(entries, dict):
        order, answers_list = entries.get("kategorien", []), entries.get("dokumente", [])
    else:
        order, answers_list = [], entries or []
    items = _items(source)
    answers = {}
    for entry in answers_list:
        if entry.get("id") in items and entry["id"] not in answers:
            answers[entry["id"]] = entry

    rows = []
    for doc_id, (item, doc) in items.items():
        a = answers.get(doc_id, {})
        auto = (a.get("kategorie") or "").strip() or SONSTIGE
        if auto == DUPLIKATE:  # Duplikate legt nur die inhaltliche Pruefung fest
            auto = SONSTIGE
        iso = _iso_date(a.get("datum")) or _iso_date(doc["dokumentdatum"])
        rows.append({
            "id": doc_id, "key": str(doc_id), "dateiname": doc["dokument"],
            "datum": ".".join(reversed(iso.split("-"))) if iso else "", "datum_iso": iso,
            "kurzfassung": (a.get("kurzfassung") or "").strip() or _short(doc["zusammenfassung"]),
            "einrichtung": (a.get("einrichtung") or "").strip() or item.get("einrichtung", ""),
            "kategorie": manual.get(doc_id) or auto, "kategorie_automatisch": auto, "manuell": doc_id in manual,
            "duplikat_von": "",
        })
    for d in duplicates:
        iso = _iso_date(d["dokumentdatum"])
        rows.append({
            "id": d["id"], "key": str(d["id"]), "dateiname": d["filename"],
            "datum": ".".join(reversed(iso.split("-"))) if iso else "", "datum_iso": iso,
            "kurzfassung": _short(d["zusammenfassung"]), "einrichtung": d["einrichtung"] or "",
            "kategorie": DUPLIKATE, "kategorie_automatisch": DUPLIKATE, "manuell": False, "duplikat_von": d["original"],
        })

    used = {r["kategorie"] for r in rows}
    ordered = [k for k in order if k in used and k not in (SONSTIGE, DUPLIKATE)]
    ordered += sorted(k for k in used if k not in ordered and k not in (SONSTIGE, DUPLIKATE))
    ordered += [k for k in (SONSTIGE, DUPLIKATE) if k in used]
    position = {k: i for i, k in enumerate(ordered)}
    rows.sort(key=lambda r: (position[r["kategorie"]], r["datum_iso"] or "9999-99-99", r["dateiname"]))
    return {"kategorien": [{"name": k, "anzahl": sum(r["kategorie"] == k for r in rows)} for k in ordered], "dokumente": rows}


def current_documents():
    entries, source, error = _entries("dokumente")
    result = apply_document_rules(entries or [], source, db.manual_categories(), db.duplicate_documents())
    if error:
        result["error"] = f"Die Dokumente konnten nicht eingeordnet werden: {error}"
    return result


def _fingerprint(art, source):
    key = f"{RULES_VERSION[art]}|{json.dumps(source, sort_keys=True)}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _load(art):
    """(Fingerabdruck, Eintraege) des letzten Stands; (None, None), wenn keiner weiterverwendbar ist.
    Staende aus Version 1.5.x tragen noch keine Regelangabe und passen zu den heutigen Regeln."""
    cached = db.get_consolidation(art)
    if not cached:
        return None, None
    fingerprint, data = cached
    if isinstance(data, dict) and "regeln" in data:
        return (fingerprint, data["daten"]) if data["regeln"] == RULES_VERSION[art] else (None, None)
    return fingerprint, data


def _save(art, source, entries):
    db.save_consolidation(art, _fingerprint(art, source), {"regeln": RULES_VERSION[art], "daten": entries})


def _cached_entries(art, source):
    fingerprint, entries = _load(art)
    return entries if source and fingerprint == _fingerprint(art, source) else None


def _new_source(source, new_ids):
    """Die Unterlagen, beschraenkt auf die noch nicht eingeordneten Nennungen."""
    result = []
    for doc in source:
        items = [i for i in doc["eintraege"] if i["id"] in new_ids]
        if items:
            result.append(dict(doc, eintraege=items))
    return result


def _update_documents(previous, source):
    items = _items(source)
    keep = [e for e in previous.get("dokumente", []) if e.get("id") in items and e.get("kategorie") != DUPLIKATE]
    new_ids = set(items) - {e["id"] for e in keep}
    order = previous.get("kategorien", [])
    if not new_ids:
        return {"kategorien": order, "dokumente": keep}
    used = sorted({e["kategorie"] for e in keep if e.get("kategorie")})
    data = claude_client.extend("dokumente", used, _new_source(source, new_ids))
    added = [e for e in data.get("dokumente", []) if e.get("id") in new_ids]
    order = order + [k for k in data.get("kategorien", []) if k not in order]
    return {"kategorien": order, "dokumente": keep + added}


_NAME_FELD = {"medikation": "wirkstoff", "diagnosen": "diagnose", "therapien": "massnahme"}


def _update_list(art, previous, source):
    items = _items(source)
    if _covered_ids(previous) - db.item_ids(art):
        # Ein Dokument wurde geloescht: seine Angaben koennen die Eintraege gepraegt haben, also neu aufbauen.
        return claude_client.consolidate(art, source)

    groups = []
    for entry in previous:
        ids = [i for i in entry.get("ids", []) if i in items]  # als Duplikat aussortierte Nennungen fallen weg
        if ids:
            groups.append(dict(entry, ids=ids, gruppe=len(groups) + 1))
    new_ids = set(items) - _covered_ids(groups)
    if not new_ids:
        return groups

    existing = [{k: v for k, v in g.items() if k != "ids"} for g in groups]
    data = claude_client.extend(art, existing, _new_source(source, new_ids))
    result_key = {"medikation": "wirkstoffe", "diagnosen": "diagnosen", "therapien": "therapien"}[art]
    assigned = {}
    for row in data.get("zuordnung", []):
        if row.get("id") in new_ids:
            assigned.setdefault(row["gruppe"], []).append(row["id"])
    changed = {e["gruppe"]: e for e in data.get(result_key, [])}

    by_number = {g["gruppe"]: g for g in groups}
    for number, entry in changed.items():
        old_ids = by_number[number]["ids"] if number in by_number else []
        by_number[number] = dict(entry, ids=old_ids)
    for number, ids in assigned.items():
        if number in by_number:
            by_number[number] = dict(by_number[number], ids=by_number[number]["ids"] + ids)
        # Nennungen ohne zugehoerigen Eintrag bleiben unzugeordnet und werden als "Bitte pruefen" angezeigt.

    # Meldet die KI denselben Wirkstoff (bzw. dieselbe Bezeichnung) als neue Gruppe, gehoert er zum vorhandenen Eintrag.
    field, first = _NAME_FELD[art], {}
    for number in sorted(by_number):
        entry = by_number[number]
        name = str(entry.get(field, "")).strip().lower()
        target = first.get(name)
        if art == "medikation" and target is not None:
            by_number[target] = dict(entry, gruppe=target, ids=by_number[target]["ids"] + entry["ids"])
            del by_number[number]
        else:
            first.setdefault(name, number)
    return [e for e in by_number.values() if e.get("ids")]


def _entries(art):
    """(Eintraege, Unterlagen, Fehlertext). Claude wird nur gefragt, wenn sich die Unterlagen geaendert haben,
    und dann moeglichst nur zu den neuen. Bei einem Fehler bleibt der bisherige Stand erhalten."""
    with _locks[art]:
        source = db.consolidation_source(art)
        if not source:
            return [], source, None
        fingerprint, previous = _load(art)
        if fingerprint == _fingerprint(art, source):
            return previous, source, None
        try:
            if not previous:
                entries = claude_client.consolidate(art, source)
            elif art == "dokumente":
                entries = _update_documents(previous, source)
            else:
                entries = _update_list(art, previous, source)
        except Exception as exc:
            return previous or None, source, str(exc)
        _save(art, source, entries)
        return entries, source, None


def current_medication(today=None):
    today = today or date.today()
    entries, source, error = _entries("medikation")
    if error and entries:
        result = apply_medication_rules(entries, today, source)
        result["error"] = f"Neue Unterlagen konnten noch nicht eingearbeitet werden: {error}"
        return result
    if error:
        # Lieber keine Liste als eine ungefilterte, die als Dauermedikation gelesen wird.
        result = apply_medication_rules([], today)
        result["error"] = f"Die Dauermedikation konnte nicht ermittelt werden: {error}"
        return result
    return apply_medication_rules(entries, today, source)


def current_diagnoses():
    entries, source, error = _entries("diagnosen")
    if error and entries:
        result = apply_diagnosis_rules(entries, source)
        result["error"] = f"Neue Unterlagen konnten noch nicht eingearbeitet werden: {error}"
        return result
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
    if error and entries:
        result = apply_therapy_rules(entries, source, today)
        result["error"] = f"Neue Unterlagen konnten noch nicht eingearbeitet werden: {error}"
        return result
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
    threads = [threading.Thread(target=fn) for fn in (current_diagnoses, current_medication, current_therapies, current_documents)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


def cached_documents():
    """Zeilen der Dokumenteinordnung aus dem Zwischenspeicher ohne API-Aufruf, sonst None."""
    source = db.consolidation_source("dokumente")
    entries = _cached_entries("dokumente", source)
    if entries is None:
        return None
    return apply_document_rules(entries, source, db.manual_categories(), db.duplicate_documents())["dokumente"]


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
