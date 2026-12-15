import json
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
    zusammenfassung TEXT,
    dokumentdatum TEXT,
    originalname TEXT,
    einrichtung TEXT,
    dokumenttyp TEXT
);

-- Zwischenspeicher der zusammengefuehrten Listen (eine Zeile je Art).
CREATE TABLE IF NOT EXISTS zusammenfuehrung (
    art TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    daten TEXT NOT NULL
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

-- Vom Nutzer ausgegraute Eintraege (art = Reiter, schluessel = kleinste Quell-ID bzw. Dokument-ID).
CREATE TABLE IF NOT EXISTS ausgeblendet (
    art TEXT NOT NULL,
    schluessel TEXT NOT NULL,
    PRIMARY KEY (art, schluessel)
);

-- Von Hand geaenderte Kategorie eines Dokuments; sie hat Vorrang vor der automatischen Einordnung.
CREATE TABLE IF NOT EXISTS dokument_kategorie (
    document_id INTEGER PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
    kategorie TEXT NOT NULL
);

-- Einfache Einstellungen (z.B. Patientenname fuer den Export).
CREATE TABLE IF NOT EXISTS einstellungen (
    schluessel TEXT PRIMARY KEY,
    wert TEXT NOT NULL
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


SCHEMA_VERSION = 4


def init_db():
    with get_conn() as conn:
        conn.executescript(SCHEMA)
        # Migrationen fuer Datenbanken aus aelteren Versionen.
        columns = [r["name"] for r in conn.execute("PRAGMA table_info(documents)")]
        if "dokumentdatum" not in columns:
            conn.execute("ALTER TABLE documents ADD COLUMN dokumentdatum TEXT")
        for column in ("originalname", "einrichtung", "dokumenttyp"):
            if column not in columns:
                conn.execute(f"ALTER TABLE documents ADD COLUMN {column} TEXT")
        if conn.execute("PRAGMA user_version").fetchone()[0] < SCHEMA_VERSION:
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def add_document(filename, stored_path, filetype, raw_text, zusammenfassung, dokumentdatum=None, originalname=None,
                 einrichtung=None, dokumenttyp=None):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO documents (filename, stored_path, filetype, upload_date, raw_text, zusammenfassung, "
            "dokumentdatum, originalname, einrichtung, dokumenttyp) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (filename, stored_path, filetype, datetime.now().isoformat(timespec="seconds"), raw_text, zusammenfassung,
             dokumentdatum, originalname, einrichtung, dokumenttyp),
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
        rows = conn.execute(
            "SELECT id, filename, originalname, filetype, upload_date, zusammenfassung FROM documents ORDER BY id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def manual_categories():
    with get_conn() as conn:
        return {r["document_id"]: r["kategorie"] for r in conn.execute("SELECT document_id, kategorie FROM dokument_kategorie")}


def set_manual_category(document_id, kategorie):
    """Leerer Name stellt die automatische Kategorie wieder her."""
    kategorie = (kategorie or "").strip()
    with get_conn() as conn:
        if kategorie:
            conn.execute("INSERT OR REPLACE INTO dokument_kategorie (document_id, kategorie) VALUES (?, ?)", (document_id, kategorie))
        else:
            conn.execute("DELETE FROM dokument_kategorie WHERE document_id = ?", (document_id,))


def get_setting(key, default=""):
    with get_conn() as conn:
        row = conn.execute("SELECT wert FROM einstellungen WHERE schluessel = ?", (key,)).fetchone()
        return row["wert"] if row else default


def set_setting(key, value):
    with get_conn() as conn:
        conn.execute("INSERT OR REPLACE INTO einstellungen (schluessel, wert) VALUES (?, ?)", (key, str(value)))


def hidden_keys(art):
    with get_conn() as conn:
        return {r["schluessel"] for r in conn.execute("SELECT schluessel FROM ausgeblendet WHERE art = ?", (art,))}


def set_hidden(art, key, hidden):
    with get_conn() as conn:
        if hidden:
            conn.execute("INSERT OR IGNORE INTO ausgeblendet (art, schluessel) VALUES (?, ?)", (art, str(key)))
        else:
            conn.execute("DELETE FROM ausgeblendet WHERE art = ? AND schluessel = ?", (art, str(key)))


def list_document_paths():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT id, stored_path FROM documents ORDER BY id")]


def set_stored_path(document_id, stored_path):
    with get_conn() as conn:
        conn.execute("UPDATE documents SET stored_path = ? WHERE id = ?", (stored_path, document_id))


def find_document(name):
    """Dokument zu einem Quellennamen: exakt, ohne Gross-/Kleinschreibung oder als eindeutiger Namensteil.
    Bei gleichem Namen gewinnt der neueste Import."""
    name = (name or "").strip().lower()
    if not name:
        return None
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute("SELECT id, filename, stored_path FROM documents ORDER BY id DESC")]
    for matches in (
        [r for r in rows if r["filename"].lower() == name],
        [r for r in rows if name in r["filename"].lower() or r["filename"].lower() in name],
    ):
        if matches and len({m["filename"].lower() for m in matches}) == 1:
            return matches[0]
    return None


_CONSOLIDATION_TABLES = {
    "medikation": ("medications", "id, medikament, dosierung, datum, status, anmerkung"),
    "diagnosen": ("diagnoses", "id, diagnose, icd_code, datum, anmerkung"),
    "therapien": ("therapies", "id, massnahme, art, datum, status, anmerkung"),
}


def _document_source():
    """Fuer die Einordnung der Dokumente: jedes Dokument ist ein Eintrag (ID = Dokument-ID)."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, filename, dokumentdatum, dokumenttyp, einrichtung, zusammenfassung, raw_text "
            "FROM documents ORDER BY id"
        ).fetchall()
    return [{
        "dokument": r["filename"],
        "dokumentdatum": r["dokumentdatum"] or "",
        "zusammenfassung": r["zusammenfassung"] or "",
        "dokumentanfang": (r["raw_text"] or "")[:600],
        "eintraege": [{"id": r["id"], "dokumenttyp": r["dokumenttyp"] or "", "einrichtung": r["einrichtung"] or ""}],
    } for r in rows]


def consolidation_source(art):
    """Alle erfassten Eintraege je Dokument - Grundlage fuer die Zusammenfuehrung."""
    if art == "dokumente":
        return _document_source()
    table, columns = _CONSOLIDATION_TABLES[art]
    with get_conn() as conn:
        docs = conn.execute(
            "SELECT id, filename, dokumentdatum, zusammenfassung, raw_text FROM documents ORDER BY id"
        ).fetchall()
        source = []
        for d in docs:
            rows = conn.execute(f"SELECT {columns} FROM {table} WHERE document_id = ? ORDER BY id", (d["id"],)).fetchall()
            if rows:
                source.append({
                    "dokument": d["filename"],
                    "dokumentdatum": d["dokumentdatum"] or "",
                    "zusammenfassung": d["zusammenfassung"] or "",
                    "dokumentanfang": (d["raw_text"] or "")[:600],
                    "eintraege": [dict(r) for r in rows],
                })
        return source


def get_consolidation(art):
    with get_conn() as conn:
        row = conn.execute("SELECT fingerprint, daten FROM zusammenfuehrung WHERE art = ?", (art,)).fetchone()
        return (row["fingerprint"], json.loads(row["daten"])) if row else None


def save_consolidation(art, fingerprint, daten):
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO zusammenfuehrung (art, fingerprint, daten) VALUES (?, ?, ?)",
            (art, fingerprint, json.dumps(daten, ensure_ascii=False)),
        )


def delete_document(document_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))


def all_documents_context(dauermedikation=None, diagnosen=None, therapien=None):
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
        parts.append("--- Alle Diagnosenennungen je Dokument (mit Wiederholungen) ---")
        for d in diag:
            parts.append(f"- {d['diagnose']} (ICD: {d['icd_code'] or '-'}, Datum: {d['datum'] or '-'}, Quelle: {d['quelle_datei']})")

    if diagnosen:
        parts.append("--- Diagnosen (zusammengefuehrt) ---")
        for d in diagnosen:
            parts.append(
                f"- {d.get('diagnose')} (ICD: {d.get('icd_code') or '-'}, Datum: {d.get('datum') or '-'}, "
                f"Status: {d.get('status') or '-'}, Hinweis: {d.get('anmerkung') or '-'})"
            )

    if therapien:
        parts.append("--- Therapien und Verfahrensweise (zusammengefuehrt) ---")
        for t in therapien:
            parts.append(
                f"- {t.get('massnahme')} (Status: {t.get('status') or '-'}, Datum: {t.get('datum') or '-'}, "
                f"Stand: {t.get('stand') or '-'}, Hinweis: {t.get('anmerkung') or '-'})"
            )

    if dauermedikation:
        parts.append("--- Aktuelle Dauermedikation (zusammengefuehrt) ---")
        for m in dauermedikation:
            parts.append(
                f"- {m.get('wirkstoff')} / {m.get('medikament')} (Dosierung: {m.get('dosierung') or '-'}, "
                f"Einnahme: {m.get('einnahme') or '-'}, "
                f"Stand: {m.get('stand') or '-'}, Hinweis: {m.get('anmerkung') or '-'})"
            )

    if med:
        parts.append("--- Alle in Dokumenten erwaehnten Medikamente (auch fruehere und einmalige Gaben) ---")
        for m in med:
            parts.append(
                f"- {m['medikament']} (Dosierung: {m['dosierung'] or '-'}, Datum: {m['datum'] or '-'}, "
                f"Status: {m['status'] or '-'}, Quelle: {m['quelle_datei']})"
            )

    if ther:
        parts.append("--- Alle Therapienennungen je Dokument (mit Wiederholungen) ---")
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
