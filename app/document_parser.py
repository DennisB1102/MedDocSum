import base64
from pathlib import Path

from docx import Document as DocxDocument
from pypdf import PdfReader

IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


def _read_docx_text(path: Path) -> str:
    doc = DocxDocument(str(path))
    lines = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                lines.append(" | ".join(cells))
    return "\n".join(lines)


def _try_extract_pdf_text(path: Path) -> str | None:
    try:
        reader = PdfReader(str(path))
        pages_text = [page.extract_text() or "" for page in reader.pages]
        text = "\n".join(pages_text).strip()
        # Heuristik: sehr wenig Text pro Seite deutet auf ein gescanntes PDF ohne
        # eingebetteten Text hin - dann verlassen wir uns auf Claudes Bildanalyse.
        if len(reader.pages) and len(text) / max(len(reader.pages), 1) < 40:
            return None
        return text
    except Exception:
        return None


def prepare_document(filepath: str):
    """
    Liest eine Datei ein und liefert:
      - content_block: dict fuer die Anthropic Messages API (document/image/text)
      - raw_text: bestmoeglich extrahierter Klartext fuer die lokale Ablage/Chat-Kontext (kann None sein)
      - filetype: kurzes Label
    """
    path = Path(filepath)
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        data = base64.standard_b64encode(path.read_bytes()).decode("utf-8")
        content_block = {
            "type": "document",
            "source": {"type": "base64", "media_type": "application/pdf", "data": data},
        }
        raw_text = _try_extract_pdf_text(path)
        return content_block, raw_text, "pdf"

    if suffix == ".docx":
        raw_text = _read_docx_text(path)
        content_block = {"type": "text", "text": raw_text}
        return content_block, raw_text, "docx"

    if suffix in IMAGE_TYPES:
        data = base64.standard_b64encode(path.read_bytes()).decode("utf-8")
        content_block = {
            "type": "image",
            "source": {"type": "base64", "media_type": IMAGE_TYPES[suffix], "data": data},
        }
        return content_block, None, "bild"

    if suffix == ".txt":
        raw_text = path.read_text(encoding="utf-8", errors="ignore")
        content_block = {"type": "text", "text": raw_text}
        return content_block, raw_text, "text"

    raise ValueError(f"Nicht unterstuetztes Dateiformat: {suffix}")
