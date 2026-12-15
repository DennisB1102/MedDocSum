"""Zusammenfassung zum Export: waehlt die Inhalte aus und baut daraus ein Dokumentmodell (ohne Dateiformat)."""
import consolidation

TITEL = {"uebersicht": "Zusammenfassung der Befunde", "bericht": "Zusammenfassender Bericht zur Krankengeschichte"}
HINWEIS = ("Dieses Dokument wurde automatisch aus den hinterlegten Unterlagen erstellt und ersetzt keine ärztliche "
           "Beurteilung. Bitte vor der Verwendung auf Richtigkeit prüfen.")

DOC_COLUMNS = ["Datum", "Befund / Inhalt (Kurzfassung)", "Quelle", "Original"]
DOC_WIDTHS = [0.12, 0.42, 0.32, 0.14]
MED_COLUMNS = ["Wirkstoff", "Präparat", "Dosierung", "Einnahme", "Anmerkung", "Stand"]
MED_WIDTHS = [0.16, 0.17, 0.13, 0.12, 0.27, 0.15]
DIAG_COLUMNS = ["Diagnose", "ICD-10", "Datum", "Status", "Anmerkung"]
DIAG_WIDTHS = [0.32, 0.11, 0.12, 0.12, 0.33]
THER_COLUMNS = ["Maßnahme", "Art", "Datum / Stand", "Status", "Anmerkung"]
THER_WIDTHS = [0.32, 0.13, 0.14, 0.14, 0.27]


def _visible(rows, opts):
    return [r for r in rows if opts.get("ausgeblendete") or not r.get("ausgeblendet")]


def select(opts, docs, diagnosen, medikation, therapien):
    """Waehlt aus den aktuellen Listen aus, was exportiert werden soll."""
    wanted = set(opts.get("kategorien") or [])
    categories = []
    for category in docs.get("kategorien", []):
        if category["name"] not in wanted:
            continue
        rows = _visible([d for d in docs.get("dokumente", []) if d["kategorie"] == category["name"]], opts)
        if rows:
            categories.append({"name": category["name"], "dokumente": rows})
    return {
        "kategorien": categories,
        "medikation": _visible(medikation.get("dauermedikation", []), opts) if opts.get("medikation") else [],
        "diagnosen": _visible(diagnosen.get("diagnosen", []), opts) if opts.get("diagnosen") else [],
        "offen": _visible(therapien.get("offen", []), opts) if opts.get("therapien") else [],
        "durchgefuehrt": _visible(therapien.get("durchgefuehrt", []), opts) if opts.get("therapien") else [],
    }


def _german(value):
    value = (value or "").strip()
    if len(value) == 10 and value[4] == "-" and value[7] == "-":
        return ".".join(reversed(value.split("-")))
    return value


def report_payload(sel, opts):
    """Was an Claude geht, um die Textteile des Berichts zu formulieren: nur die gewaehlten Inhalte."""
    return {
        "kategorien": [
            {"name": c["name"], "dokumente": [
                {"datum": d["datum"], "einrichtung": d["einrichtung"], "kurzfassung": d["kurzfassung"]} for d in c["dokumente"]]}
            for c in sel["kategorien"] if c["name"] != consolidation.DUPLIKATE],
        "diagnosen": [{"diagnose": d["diagnose"], "icd": d.get("icd_code", ""), "datum": d.get("datum", ""),
                       "status": d.get("status", ""), "anmerkung": d.get("anmerkung", "")} for d in sel["diagnosen"]],
        "medikation": [{"wirkstoff": m["wirkstoff"], "praeparat": m["medikament"], "dosierung": m["dosierung"],
                        "einnahme": m["einnahme"]} for m in sel["medikation"]],
        "therapien_offen": [{"massnahme": t["massnahme"], "status": t.get("status", ""), "anmerkung": t.get("anmerkung", "")}
                            for t in sel["offen"]],
        "therapien_durchgefuehrt": [{"massnahme": t["massnahme"], "datum": t.get("datum", ""), "anmerkung": t.get("anmerkung", "")}
                                    for t in sel["durchgefuehrt"]],
    }


# ---------------------------------------------------------------- Bausteine

def _head(text):
    return {"typ": "ueberschrift", "text": text}


def _sub(text):
    return {"typ": "unterueberschrift", "text": text}


def _para(text):
    return {"typ": "absatz", "text": text}


def _table(columns, widths, rows):
    return {"typ": "tabelle", "spalten": columns, "breiten": widths, "zeilen": rows}


def _doc_table(rows, link_for):
    out = []
    for d in rows:
        text = d["kurzfassung"]
        if d.get("duplikat_von"):
            text += f" (Zweitkopie von {d['duplikat_von']})"
        link = link_for(d)
        out.append([d["datum"], text, d["einrichtung"], {"text": "Original öffnen", "link": link} if link else "nicht verfügbar"])
    return _table(DOC_COLUMNS, DOC_WIDTHS, out)


def _med_table(rows):
    return _table(MED_COLUMNS, MED_WIDTHS, [
        [m["wirkstoff"], m["medikament"], m["dosierung"], m["einnahme"], m.get("anmerkung", ""), _german(m.get("stand", ""))]
        for m in rows])


def _diag_table(rows):
    return _table(DIAG_COLUMNS, DIAG_WIDTHS, [
        [d["diagnose"], d.get("icd_code", ""), _german(d.get("datum", "")), d.get("status", ""), d.get("anmerkung", "")] for d in rows])


def _ther_table(rows):
    return _table(THER_COLUMNS, THER_WIDTHS, [
        [t["massnahme"], t.get("art", ""), _german(t.get("datum", "")) or _german(t.get("stand", "")), t.get("status", ""), t.get("anmerkung", "")]
        for t in rows])


def _medication_blocks(sel, head):
    if not sel["medikation"]:
        return []
    return [head, _med_table(sel["medikation"])]


def compose(sel, opts, today, report, link_for):
    layout = opts.get("layout") if opts.get("layout") in TITEL else "uebersicht"
    name, born = (opts.get("patient_name") or "").strip(), (opts.get("geburtsdatum") or "").strip()
    patient = f"{name}, geb. {born}" if name and born else (name or (f"geb. {born}" if born else ""))
    model = {"titel": TITEL[layout], "patient": patient, "erstellt": today.strftime("%d.%m.%Y"), "hinweis": HINWEIS, "bloecke": []}
    blocks = model["bloecke"]

    if layout == "uebersicht":
        blocks += _medication_blocks(sel, _head("Aktuelle Dauermedikation"))
        if sel["diagnosen"]:
            blocks += [_head("Diagnosen"), _diag_table(sel["diagnosen"])]
        if sel["offen"]:
            blocks += [_head("Offene Therapien und Empfehlungen"), _ther_table(sel["offen"])]
        if sel["durchgefuehrt"]:
            blocks += [_head("Durchgeführte Maßnahmen"), _ther_table(sel["durchgefuehrt"])]
        for number, category in enumerate(sel["kategorien"], 1):
            blocks += [_head(f"{number}. {category['name']}"), _doc_table(category["dokumente"], link_for)]
        return model

    # Bericht, aufgebaut wie ein Entlassbericht
    counter = [0]

    def numbered(title):
        counter[0] += 1
        return _head(f"{counter[0]}. {title}")

    if sel["diagnosen"]:
        current = [d for d in sel["diagnosen"] if d.get("status") == "aktuell"]
        others = [d for d in sel["diagnosen"] if d.get("status") != "aktuell"]
        blocks.append(numbered("Diagnosen"))
        if current:
            blocks += [_sub("Aktuelle Diagnosen"), _diag_table(current)]
        if others:
            blocks += [_sub("Vorerkrankungen und Zustände"), _diag_table(others)]
    if report and (report.get("zusammenfassung") or "").strip():
        blocks += [numbered("Zusammenfassung"), _para(report["zusammenfassung"].strip())]
    if report:
        verlauf = {}
        for entry in report.get("verlauf", []):
            verlauf.setdefault(entry.get("kategorie"), (entry.get("text") or "").strip())
        parts = [(c["name"], verlauf[c["name"]]) for c in sel["kategorien"] if verlauf.get(c["name"])]
        if parts:
            blocks.append(numbered("Krankheitsverlauf"))
            for category, text in parts:
                blocks += [_sub(category), _para(text)]
    if sel["durchgefuehrt"]:
        blocks += [numbered("Durchgeführte Maßnahmen"), _ther_table(sel["durchgefuehrt"])]
    if sel["medikation"]:
        blocks += [numbered("Aktuelle Medikation"), _med_table(sel["medikation"])]
    if sel["offen"]:
        blocks += [numbered("Empfehlungen und weiteres Vorgehen"), _ther_table(sel["offen"])]
    if sel["kategorien"]:
        blocks.append(numbered("Anlage: Dokumentenübersicht"))
        for category in sel["kategorien"]:
            blocks += [_sub(category["name"]), _doc_table(category["dokumente"], link_for)]
    return model
