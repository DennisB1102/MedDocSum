"""Ablage der importierten Originaldokumente im Ordner 'documents' und Oeffnen per Klick."""
import os
import re
import shutil
from pathlib import Path

import db
from config import DOCUMENTS_DIR, LEGACY_DOCUMENTS_DIR

open_file = getattr(os, "startfile", None)  # nur unter Windows vorhanden; in Tests ersetzbar

_TIMESTAMP_PREFIX = re.compile(r"^\d{14}_")
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"})
MAX_NAME_LENGTH = 100


def _part(text):
    """Ein Namensbestandteil: Umlaute aufgeloest, keine Sonderzeichen, Leerzeichen als Unterstrich."""
    text = str(text or "").translate(_UMLAUTS)
    text = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", text)
    return re.sub(r"[\s_]+", "_", text).strip("_. ")


def suggest_name(original_name, analysis):
    """Dateiname nach dem Schema JJJJ-MM-TT_Dokumenttyp_Einrichtung_Thema; sonst bleibt der Originalname."""
    original = Path(original_name)
    if analysis.get("dateiname_ok"):
        return original.name
    doc_type = _part(analysis.get("dokumenttyp"))
    if not doc_type:
        return original.name

    date = str(analysis.get("dokumentdatum") or "").strip()
    date = date if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) else ""
    parts = [date, doc_type, _part(analysis.get("einrichtung")), _part(analysis.get("thema"))]
    stem = "_".join(p for p in parts if p)
    suffix = original.suffix.lower()
    return stem[: MAX_NAME_LENGTH - len(suffix)].rstrip("_. ") + suffix


DUPLICATE_FOLDER = "duplikate"


def duplicate_dir():
    return DOCUMENTS_DIR / DUPLICATE_FOLDER


def unique_path(directory, name):
    """Freier Name in 'directory'; er ist zugleich in 'documents' und 'documents/duplikate' noch nicht vergeben,
    damit die Quellenangaben in den Tabellen eindeutig bleiben."""
    candidate = Path(directory) / name
    stem, suffix, number = candidate.stem, candidate.suffix, 2
    while candidate.exists() or (DOCUMENTS_DIR / candidate.name).exists() or (duplicate_dir() / candidate.name).exists():
        candidate = Path(directory) / f"{stem} ({number}){suffix}"
        number += 1
    return candidate


def store(source, name=None):
    """Legt eine Kopie im Ordner 'documents' ab und liefert den Zielpfad."""
    source = Path(source)
    if source.parent == DOCUMENTS_DIR:
        return source
    DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)
    target = unique_path(DOCUMENTS_DIR, name or source.name)
    shutil.copy2(source, target)
    return target


def resolve(stored_path):
    """Findet die Datei auch dann, wenn der Programmordner verschoben wurde."""
    path = Path(stored_path)
    for candidate in (path, DOCUMENTS_DIR / path.name, duplicate_dir() / path.name, LEGACY_DOCUMENTS_DIR / path.name):
        if candidate.is_file():
            return candidate
    return None


def migrate():
    """Kopiert Dokumente aus frueheren Versionen einmalig in den Ordner 'documents'. Alte Dateien bleiben liegen."""
    for doc in db.list_document_paths():
        try:
            current = resolve(doc["stored_path"])
            if current is None:
                continue
            if current.parent in (DOCUMENTS_DIR, duplicate_dir()):
                target = current
            else:
                target = unique_path(DOCUMENTS_DIR, _TIMESTAMP_PREFIX.sub("", current.name))
                shutil.copy2(current, target)
            if str(target) != doc["stored_path"]:
                db.set_stored_path(doc["id"], str(target))
        except OSError:
            continue  # unlesbare Einzeldatei: weiter mit den anderen


def open_document(name):
    doc = db.find_document(name)
    if doc is None:
        return {"ok": False, "error": f"Dokument nicht gefunden: {name}"}
    path = resolve(doc["stored_path"])
    if path is None:
        return {"ok": False, "error": f"Die Datei {doc['filename']} liegt nicht mehr im Ordner documents."}
    try:
        open_file(str(path))
    except (OSError, TypeError) as exc:
        return {"ok": False, "error": f"Die Datei konnte nicht geöffnet werden: {exc}"}
    return {"ok": True}
