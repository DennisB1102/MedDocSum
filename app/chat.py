"""Werkzeuge der KI-Anfrage: Claude bekommt nur eine Uebersicht und holt sich Einzelheiten selbst.
So muss nicht bei jeder Frage der Text aller Dokumente mitgeschickt werden."""
import db

MAX_HITS = 15
MAX_READ = 5
MAX_TEXT = 6000
SNIPPET = 160

TOOLS = [
    {
        "name": "dokumente_suchen",
        "description": "Durchsucht Text, Zusammenfassung und erfasste Einträge aller Dokumente nach Begriffen und "
                       "liefert passende Dokumente mit Textausschnitten. Mehrere Schreibweisen oder Synonyme "
                       "gleichzeitig angeben (z.B. 'Allergie', 'Unverträglichkeit').",
        "strict": True,
        "input_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {"begriffe": {"type": "array", "items": {"type": "string"}}},
            "required": ["begriffe"],
        },
    },
    {
        "name": "dokumente_lesen",
        "description": f"Liefert den Text und die erfassten Einträge einzelner Dokumente (höchstens {MAX_READ} je Aufruf). "
                       "Die ID steht in der Übersicht in eckigen Klammern.",
        "strict": True,
        "input_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {"ids": {"type": "array", "items": {"type": "integer"}}},
            "required": ["ids"],
        },
    },
]


def _head(doc):
    return f"[{doc['id']}] {doc['dokumentdatum'] or 'ohne Datum'} | {doc['filename']}"


def _search(terms):
    terms = [t.strip().lower() for t in terms if t and t.strip()]
    hits = []
    for doc in db.chat_documents():
        text = " ".join("\n".join([doc["filename"], doc["zusammenfassung"], doc["raw_text"], *doc["eintraege"]]).split())
        lower = text.lower()
        found = [t for t in terms if t in lower]
        if not found:
            continue
        snippets = []
        for term in found[:3]:
            at = lower.index(term)
            snippets.append("… " + text[max(0, at - SNIPPET // 2): at + len(term) + SNIPPET // 2] + " …")
        hits.append((len(found), doc["dokumentdatum"] or "", _head(doc) + "\n" + "\n".join(snippets)))
    if not hits:
        return "Keine Treffer."
    hits.sort(key=lambda h: (h[0], h[1]), reverse=True)
    out = "\n\n".join(h[2] for h in hits[:MAX_HITS])
    if len(hits) > MAX_HITS:
        out += f"\n\n({len(hits) - MAX_HITS} weitere Treffer; Suche bei Bedarf eingrenzen.)"
    return out


def _read(ids):
    docs = {d["id"]: d for d in db.chat_documents()}
    parts = []
    for document_id in ids[:MAX_READ]:
        doc = docs.get(document_id)
        if doc is None:
            parts.append(f"--- [{document_id}] nicht gefunden ---")
            continue
        text = doc["raw_text"]
        if len(text) > MAX_TEXT:
            text = text[:MAX_TEXT] + " [...gekürzt, gezielt mit dokumente_suchen weitersuchen...]"
        parts.append("\n".join([
            f"--- {_head(doc)} ---",
            f"Zusammenfassung: {doc['zusammenfassung']}",
            "Erfasste Einträge:", *[f"- {e}" for e in doc["eintraege"]],
            f"Text:\n{text}" if text else "Text: nicht vorhanden (eingescanntes Dokument).",
        ]))
    return "\n\n".join(parts) or "Keine IDs angegeben."


def run_tool(name, data):
    if name == "dokumente_suchen":
        return _search(data.get("begriffe") or [])
    if name == "dokumente_lesen":
        return _read(data.get("ids") or [])
    return f"Unbekanntes Werkzeug: {name}"
