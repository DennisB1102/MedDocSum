import sqlite3
from contextlib import contextmanager
from datetime import datetime

from config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    filetype TEXT NOT NULL,
    upload_date TEXT NOT NULL,
    raw_text TEXT,
    zusammenfassung TEXT
);

CREATE TABLE IF NOT EXISTS diagnoses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    diagnose TEXT NOT NULL,
    icd_code TEXT,
    datum TEXT,
    anmerkung TEXT
);

CREATE TABLE IF NOT EXISTS medications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    medikament TEXT NOT NULL,
    dosierung TEXT,
    datum TEXT,
    status TEXT,
    anmerkung TEXT
);

CREATE TABLE IF NOT EXISTS therapies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    massnahme TEXT NOT NULL,
    art TEXT,
    datum TEXT,
    status TEXT,
    anmerkung TEXT
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    timestamp TEXT NOT NULL
);
"""


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


SCHEMA_VERSION = 1


def init_db():
    with get_conn() as conn:
        conn.executescript(SCHEMA)
        # Grundlage fuer kuenftige Schema-Migrationen bei Updates.
        if conn.execute("PRAGMA user_version").fetchone()[0] < SCHEMA_VERSION:
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def add_document(filename, stored_path, filetype, raw_text, zusammenfassung):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO documents (filename, stored_path, filetype, upload_date, raw_text, zusammenfassung) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (filename, stored_path, filetype, datetime.now().isoformat(timespec="seconds"), raw_text, zusammenfassung),
        )
        return cur.lastrowid


def add_diagnoses(document_id, diagnosen):
    with get_conn() as conn:
        for d in diagnosen:
            conn.execute(
                "INSERT INTO diagnoses (document_id, diagnose, icd_code, datum, anmerkung) VALUES (?, ?, ?, ?, ?)",
                (document_id, d.get("diagnose", ""), d.get("icd_code"), d.get("datum"), d.get("anmerkung")),
            )


def add_medications(document_id, medikationen):
    with get_conn() as conn:
        for m in medikationen:
            conn.execute(
                "INSERT INTO medications (document_id, medikament, dosierung, datum, status, anmerkung) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (document_id, m.get("medikament", ""), m.get("dosierung"), m.get("datum"), m.get("status"), m.get("anmerkung")),
            )


def add_therapies(document_id, therapien):
    with get_conn() as conn:
        for t in therapien:
            conn.execute(
                "INSERT INTO therapies (document_id, massnahme, art, datum, status, anmerkung) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (document_id, t.get("massnahme", ""), t.get("art"), t.get("datum"), t.get("status"), t.get("anmerkung")),
            )


def list_documents():
    with get_conn() as conn:
        rows = conn.execute("SELECT id, filename, filetype, upload_date, zusammenfassung FROM documents ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


def list_diagnoses():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT diagnoses.*, documents.filename AS quelle_datei "
            "FROM diagnoses JOIN documents ON documents.id = diagnoses.document_id "
            "ORDER BY diagnoses.id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def list_medications():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT medications.*, documents.filename AS quelle_datei "
            "FROM medications JOIN documents ON documents.id = medications.document_id "
            "ORDER BY medications.id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def list_therapies():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT therapies.*, documents.filename AS quelle_datei "
            "FROM therapies JOIN documents ON documents.id = therapies.document_id "
            "ORDER BY therapies.id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def delete_document(document_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))


def all_documents_context():
    """Kompakter Textkontext aus allen Dokumenten fuer KI-Anfragen (Chat)."""
    with get_conn() as conn:
        docs = conn.execute("SELECT id, filename, raw_text, zusammenfassung FROM documents ORDER BY id").fetchall()
        diag = conn.execute(
            "SELECT diagnoses.*, documents.filename AS quelle_datei "
            "FROM diagnoses JOIN documents ON documents.id = diagnoses.document_id"
        ).fetchall()
        med = conn.execute(
            "SELECT medications.*, documents.filename AS quelle_datei "
            "FROM medications JOIN documents ON documents.id = medications.document_id"
        ).fetchall()
        ther = conn.execute(
            "SELECT therapies.*, documents.filename AS quelle_datei "
            "FROM therapies JOIN documents ON documents.id = therapies.document_id"
        ).fetchall()

    parts = []
    for d in docs:
        parts.append(f"--- Dokument: {d['filename']} ---")
        if d["zusammenfassung"]:
            parts.append(f"Zusammenfassung: {d['zusammenfassung']}")
        if d["raw_text"]:
            text = d["raw_text"]
            if len(text) > 6000:
                text = text[:6000] + " [...gekuerzt...]"
            parts.append(f"Volltext:\n{text}")

    if diag:
        parts.append("--- Alle erfassten Diagnosen ---")
        for d in diag:
            parts.append(f"- {d['diagnose']} (ICD: {d['icd_code'] or '-'}, Datum: {d['datum'] or '-'}, Quelle: {d['quelle_datei']})")

    if med:
        parts.append("--- Alle erfassten Medikationen ---")
        for m in med:
            parts.append(
                f"- {m['medikament']} (Dosierung: {m['dosierung'] or '-'}, Datum: {m['datum'] or '-'}, "
                f"Status: {m['status'] or '-'}, Quelle: {m['quelle_datei']})"
            )

    if ther:
        parts.append("--- Alle erfassten Therapien/Massnahmen ---")
        for t in ther:
            parts.append(
                f"- {t['massnahme']} (Art: {t['art'] or '-'}, Datum: {t['datum'] or '-'}, "
                f"Status: {t['status'] or '-'}, Quelle: {t['quelle_datei']})"
            )

    return "\n".join(parts)


def add_chat_message(role, content):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO chat_messages (role, content, timestamp) VALUES (?, ?, ?)",
            (role, content, datetime.now().isoformat(timespec="seconds")),
        )


def list_chat_messages():
    with get_conn() as conn:
        rows = conn.execute("SELECT role, content, timestamp FROM chat_messages ORDER BY id").fetchall()
        return [dict(r) for r in rows]
