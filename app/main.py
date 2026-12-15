import sys
import threading
import traceback
from pathlib import Path

import webview

sys.path.insert(0, str(Path(__file__).resolve().parent))

import db
import claude_client
import consolidation
import config
import documents
import importer
import updater
from config import FRONTEND_DIR
from document_parser import prepare_document
from version import VERSION


class Api:
    def __init__(self, existing_install=False):
        self._existing_install = existing_install
        self._job = None
        self._job_lock = threading.Lock()

    def get_whats_new(self):
        return updater.whats_new(self._existing_install)

    def get_app_info(self):
        return {"version": VERSION, "has_api_key": bool(config.get_api_key())}

    def save_api_key(self, key):
        key = (key or "").strip()
        if not key or any(c.isspace() for c in key):
            return {"ok": False, "error": "Ungueltiger API-Key (leer oder mit Leerzeichen)."}
        config.save_api_key(key)
        return {"ok": True}

    def check_update(self):
        return updater.check_for_update()

    def apply_update(self):
        result = updater.download_and_install()
        if result["ok"]:
            # Die neue Instanz laeuft bereits; dieses Fenster nach der Antwort an die Oberflaeche schliessen.
            threading.Timer(1.0, lambda: webview.windows[0].destroy()).start()
        return result

    def import_documents(self):
        """Oeffnet den nativen Datei-Dialog und startet den Import im Hintergrund."""
        file_types = (
            "Medizinische Dokumente (*.pdf;*.docx;*.txt;*.png;*.jpg;*.jpeg)",
            "Alle Dateien (*.*)",
        )
        paths = webview.windows[0].create_file_dialog(
            webview.OPEN_DIALOG, allow_multiple=True, file_types=file_types
        )
        if not paths:
            return {"ok": True, "started": 0}
        return self._start_import(paths)

    def _start_import(self, paths):
        with self._job_lock:
            if self._job and not self._job.finished:
                return {"ok": False, "error": "Es läuft bereits ein Import."}
            job = importer.ImportJob(
                paths, lambda p: self._import_single(p, lambda: job.cancelled), consolidation.refresh_all
            )
            self._job = job
            job.start()
        return {"ok": True, "started": len(paths)}

    def cancel_import(self):
        if self._job:
            self._job.cancel()
        return {"ok": True}

    def open_document(self, name):
        return documents.open_document(name)

    def get_import_progress(self):
        return self._job.snapshot() if self._job else None

    def _import_single(self, filepath, cancelled=lambda: False):
        path = Path(filepath)
        content_block, raw_text, filetype = prepare_document(str(path))
        result = claude_client.analyze_document(content_block, path.name)
        if cancelled():
            raise importer.Cancelled()  # nichts ablegen, nichts speichern

        # Erst nach erfolgreicher Analyse ablegen, damit im Ordner keine Reste fehlgeschlagener Importe liegen.
        stored_path = documents.store(path, documents.suggest_name(path.name, result))
        document_id = db.add_document(
            filename=stored_path.name,
            stored_path=str(stored_path),
            filetype=filetype,
            raw_text=raw_text,
            zusammenfassung=result.get("zusammenfassung", ""),
            dokumentdatum=result.get("dokumentdatum", ""),
            originalname=path.name,
        )
        db.add_diagnoses(document_id, result.get("diagnosen", []))
        db.add_medications(document_id, result.get("medikationen", []))
        db.add_therapies(document_id, result.get("therapien", []))

        return {"id": document_id, "filename": stored_path.name}

    def get_documents(self):
        return db.list_documents()

    def get_diagnoses(self):
        return consolidation.current_diagnoses()

    def get_medications(self):
        return consolidation.current_medication()

    def get_therapies(self):
        return consolidation.current_therapies()

    def delete_document(self, document_id):
        db.delete_document(document_id)
        return {"ok": True}

    def get_chat_history(self):
        return db.list_chat_messages()

    def send_chat_message(self, question):
        history = db.list_chat_messages()
        context_text = db.all_documents_context(
            consolidation.cached_medication(), consolidation.cached_diagnoses(), consolidation.cached_therapies()
        )
        if not context_text.strip():
            answer = "Es sind noch keine Dokumente erfasst. Bitte zuerst ueber 'Dokumente importieren' Unterlagen hinzufuegen."
        else:
            answer = claude_client.chat_query(question, context_text, history)

        db.add_chat_message("user", question)
        db.add_chat_message("assistant", answer)
        return {"answer": answer}


def main():
    try:
        updater.cleanup_after_update()
        existing_install = config.DB_PATH.exists()
        db.init_db()
        documents.migrate()
        api = Api(existing_install)
        webview.create_window(
            f"MedDocSum {VERSION} - Medizinische Aktenverwaltung",
            str(FRONTEND_DIR / "index.html"),
            js_api=api,
            width=1200,
            height=800,
            min_size=(900, 600),
        )
        webview.start()
    except Exception:
        # Ohne Konsolenfenster waeren Startfehler sonst unsichtbar.
        config.LOG_PATH.write_text(traceback.format_exc(), encoding="utf-8")
        raise


if __name__ == "__main__":
    main()
