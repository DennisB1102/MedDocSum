"""Erkennt doppelte Dokumente am Inhalt und legt sie in documents/duplikate ab. Geloescht wird nichts."""
import hashlib
import shutil
from pathlib import Path

import claude_client
import db
import documents
from document_parser import prepare_document

# Erst ab dieser Laenge gilt gleicher Text als Beweis; kurze Standardtexte waeren zu unsicher.
MIN_TEXT = 200
MAX_CANDIDATES = 8


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _normalized(text):
    return " ".join((text or "").lower().split())


def _hash_of(row):
    if row["datei_hash"]:
        return row["datei_hash"]
    path = documents.resolve(row["stored_path"])
    if path is None:
        return None
    digest = file_hash(path)
    db.update_document(row["id"], datei_hash=digest)
    return digest


def find_exact(path, raw_text, before_id=None):
    """ID des Originals, wenn Datei oder Text bereits vorhanden sind, sonst None. Ohne KI-Aufruf."""
    digest, text = file_hash(path), _normalized(raw_text)
    for row in db.dedupe_rows(before_id):
        if _hash_of(row) == digest or (len(text) >= MIN_TEXT and _normalized(row["raw_text"]) == text):
            return row["duplikat_von"] or row["id"]
    return None


def find_similar(content_block, datum, before_id=None):
    """ID eines Dokuments mit demselben Inhalt (z.B. anderer Scan). Verglichen wird nur bei gleichem Datum."""
    candidates = [r for r in db.dedupe_rows(before_id)
                  if not r["duplikat_von"] and (r["dokumentdatum"] or "") == (datum or "")]
    for row in candidates[-MAX_CANDIDATES:]:
        path = documents.resolve(row["stored_path"])
        if path is None:
            continue
        if claude_client.same_document(prepare_document(str(path))[0], content_block):
            return row["id"]
    return None


def file_away(source):
    """Kopie einer bereits vorhandenen Datei in den Duplikate-Ordner (dieselbe Datei nur einmal)."""
    folder = documents.duplicate_dir()
    folder.mkdir(parents=True, exist_ok=True)
    digest = file_hash(source)
    if not any(p.is_file() and file_hash(p) == digest for p in folder.iterdir()):
        shutil.copy2(source, documents.unique_path(folder, Path(source).name))


def _move(document_id, folder):
    row = db.get_document(document_id)
    path = documents.resolve(row["stored_path"])
    if path is None or path.parent == folder:
        return
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / path.name
    if target.exists():
        target = documents.unique_path(folder, path.name)
    shutil.move(str(path), str(target))
    db.update_document(document_id, filename=target.name, stored_path=str(target))


def mark(document_id, original_id):
    _move(document_id, documents.duplicate_dir())
    db.update_document(document_id, duplikat_von=original_id)
    db.repoint_duplicates(document_id, original_id)


def restore(document_id, remember=True):
    """Holt ein Dokument aus dem Duplikate-Ordner zurueck. remember: nicht erneut aussortieren."""
    _move(document_id, documents.DOCUMENTS_DIR)
    db.update_document(document_id, duplikat_von=None, kein_duplikat=1 if remember else 0)


def release(original_id):
    """Vor dem Loeschen eines Originals: das erste Duplikat rueckt nach, damit der Inhalt erhalten bleibt."""
    copies = db.duplicate_ids(original_id)
    if not copies:
        return
    first = copies[0]
    restore(first, remember=False)
    db.update_document(first, duplikat_geprueft=1)
    db.repoint_duplicates(original_id, first)
