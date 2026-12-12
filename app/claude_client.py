import anthropic

import config
from config import ANTHROPIC_MODEL

_client = None
_client_key = None


def get_client():
    global _client, _client_key
    key = config.get_api_key()
    if not key:
        raise RuntimeError("Kein API-Key hinterlegt. Bitte unter 'Einstellungen' den Anthropic API-Key eintragen.")
    if _client is None or key != _client_key:
        _client = anthropic.Anthropic(api_key=key)
        _client_key = key
    return _client


EXTRACTION_TOOL = {
    "name": "medizinische_daten_erfassen",
    "description": (
        "Erfasst die aus einem medizinischen Dokument extrahierten Diagnosen, "
        "Medikationen und Therapien/weiteren Verfahrensweisen strukturiert."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "diagnosen": {
                "type": "array",
                "description": "Alle im Dokument genannten Diagnosen.",
                "items": {
                    "type": "object",
                    "properties": {
                        "diagnose": {"type": "string", "description": "Bezeichnung der Diagnose im Klartext"},
                        "icd_code": {"type": "string", "description": "ICD-10 Code, falls im Dokument angegeben"},
                        "datum": {"type": "string", "description": "Datum der Diagnose/des Dokuments, falls erkennbar"},
                        "anmerkung": {"type": "string", "description": "Kurzer Zusatzhinweis, z.B. Schweregrad oder Kontext"},
                    },
                    "required": ["diagnose"],
                },
            },
            "medikationen": {
                "type": "array",
                "description": "Alle im Dokument genannten Medikamente/Arzneimittel.",
                "items": {
                    "type": "object",
                    "properties": {
                        "medikament": {"type": "string", "description": "Name des Medikaments/Wirkstoffs"},
                        "dosierung": {"type": "string", "description": "Dosierung, z.B. '20mg 1-0-1'"},
                        "datum": {"type": "string", "description": "Datum bzw. Zeitraum der Verordnung, falls erkennbar"},
                        "status": {"type": "string", "description": "z.B. aktuell, abgesetzt, geplant, bei Bedarf"},
                        "anmerkung": {"type": "string", "description": "Zusatzinformation, z.B. Einnahmehinweis, Grund, Dauer"},
                    },
                    "required": ["medikament"],
                },
            },
            "therapien": {
                "type": "array",
                "description": (
                    "Alle genannten Therapien, Behandlungen und weiteren Verfahrensweisen/Empfehlungen "
                    "fuer den Patienten - OHNE Medikation, diese wird ausschliesslich im Feld 'medikationen' erfasst."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "massnahme": {"type": "string", "description": "Bezeichnung der Therapie/Massnahme/Empfehlung"},
                        "art": {"type": "string", "description": "Art, z.B. Operation, Physiotherapie, Kontrolltermin, Empfehlung, Reha"},
                        "datum": {"type": "string", "description": "Datum bzw. geplanter Zeitraum, falls erkennbar"},
                        "status": {"type": "string", "description": "z.B. geplant, laufend, abgeschlossen, empfohlen"},
                        "anmerkung": {"type": "string", "description": "Zusatzinformation, z.B. Dauer, Grund"},
                    },
                    "required": ["massnahme"],
                },
            },
            "zusammenfassung": {
                "type": "string",
                "description": "Kurze Zusammenfassung des Dokumentinhalts in 2-3 Saetzen.",
            },
        },
        "required": ["diagnosen", "medikationen", "therapien", "zusammenfassung"],
    },
}


def analyze_document(content_block, filename):
    client = get_client()
    message = client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=4096,
        tools=[EXTRACTION_TOOL],
        tool_choice={"type": "tool", "name": "medizinische_daten_erfassen"},
        messages=[
            {
                "role": "user",
                "content": [
                    content_block,
                    {
                        "type": "text",
                        "text": (
                            f"Das ist das medizinische Dokument '{filename}'. "
                            "Extrahiere alle Diagnosen, alle Medikationen sowie alle sonstigen Therapien/Behandlungen/"
                            "weiteren Verfahrensweisen fuer den Patienten und erfasse sie ueber das bereitgestellte "
                            "Werkzeug. Medikamente gehoeren ausschliesslich in 'medikationen', nicht in 'therapien'. "
                            "Wenn ein Feld nicht erkennbar ist, lasse es leer statt zu spekulieren."
                        ),
                    },
                ],
            }
        ],
    )

    for block in message.content:
        if block.type == "tool_use" and block.name == "medizinische_daten_erfassen":
            return block.input

    raise RuntimeError("Claude hat keine strukturierten Daten zurueckgegeben.")


CHAT_SYSTEM_PROMPT = (
    "Du bist ein Assistent, der einer Person hilft, ihre eigenen medizinischen Unterlagen zu verstehen "
    "und zu organisieren. Du erhaeltst als Kontext die bisher erfassten Dokumente, Diagnosen und Therapien. "
    "Beantworte Fragen ausschliesslich auf Basis dieses Kontexts. Wenn eine Information im Kontext nicht "
    "enthalten ist, sage das explizit, anstatt zu raten. Gib keine eigenstaendige medizinische Beratung, "
    "sondern fasse zusammen und ordne ein, was in den Unterlagen steht. Antworte auf Deutsch."
)


def chat_query(question, context_text, history=None):
    client = get_client()
    messages = []
    for msg in (history or []):
        messages.append({"role": msg["role"], "content": msg["content"]})

    messages.append(
        {
            "role": "user",
            "content": f"Kontext aus den erfassten Unterlagen:\n\n{context_text}\n\n---\n\nFrage: {question}",
        }
    )

    message = client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=2048,
        system=CHAT_SYSTEM_PROMPT,
        messages=messages,
    )

    return "".join(block.text for block in message.content if block.type == "text")
