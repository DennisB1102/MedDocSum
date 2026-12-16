import re
import sys
import threading
import traceback
from datetime import date
from pathlib import Path

import webview

sys.path.insert(0, str(Path(__file__).resolve().parent))

import db
import chat
import claude_client
import consolidation
import config
import documents
import duplicates
import export_pdf
import importer
import summary
import updater
from config import FRONTEND_DIR
from document_parser import prepare_document
from version import VERSION


HIDEABLE = ("dokumente", "diagnosen", "medikation", "therapien")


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

        # Schon vorhandene Dateien bzw. Texte erkennt das ohne KI: nicht erneut auswerten.
        original = duplicates.find_exact(path, raw_text)
        if original is not None:
            duplicates.file_away(path)
            return {"id": None, "filename": path.name, "duplikat_von": db.get_document(original)["filename"]}

        result = claude_client.analyze_document(content_block, path.name)
        if cancelled():
            raise importer.Cancelled()  # nichts ablegen, nichts speichern

        digest = duplicates.file_hash(path)
        try:
            original, checked = duplicates.find_similar(content_block, result.get("dokumentdatum", "")), 1
        except Exception:
            original, checked = None, 0  # Vergleich nicht moeglich: spaeter ueber "Duplikate suchen" nachholen
        if cancelled():
            raise importer.Cancelled()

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
            einrichtung=result.get("einrichtung", ""),
            dokumenttyp=result.get("dokumenttyp", ""),
        )
        db.update_document(document_id, datei_hash=digest, duplikat_geprueft=checked)
        db.add_diagnoses(document_id, result.get("diagnosen", []))
        db.add_medications(document_id, result.get("medikationen", []))
        db.add_therapies(document_id, result.get("therapien", []))
        if original is not None:
            duplicates.mark(document_id, original)

        return {
            "id": document_id,
            "filename": db.get_document(document_id)["filename"],
            "duplikat_von": db.get_document(original)["filename"] if original is not None else None,
        }

    def find_duplicates(self):
        """Prueft die noch ungeprueften Dokumente im Hintergrund auf Doppelablagen."""
        rows = [r for r in db.dedupe_rows()
                if not r["duplikat_geprueft"] and not r["duplikat_von"] and not r["kein_duplikat"]]
        if not rows:
            return {"ok": True, "started": 0}
        ids = {str(documents.resolve(r["stored_path"]) or r["stored_path"]): r["id"] for r in rows}
        with self._job_lock:
            if self._job and not self._job.finished:
                return {"ok": False, "error": "Es läuft bereits ein Import."}
            job = importer.ImportJob(
                list(ids), lambda p: self._check_duplicate(ids[p], lambda: job.cancelled), consolidation.refresh_all
            )
            self._job = job
            job.start()
        return {"ok": True, "started": len(ids)}

    def _check_duplicate(self, document_id, cancelled):
        row = db.get_document(document_id)
        path = documents.resolve(row["stored_path"])
        if path is None:
            raise RuntimeError("Die Datei liegt nicht mehr im Ordner documents.")
        original = duplicates.find_exact(path, row["raw_text"], before_id=document_id)
        if original is None:
            original = duplicates.find_similar(prepare_document(str(path))[0], row["dokumentdatum"], before_id=document_id)
        if cancelled():
            raise importer.Cancelled()
        db.update_document(document_id, duplikat_geprueft=1)
        name = None
        if original is not None and original != document_id:
            duplicates.mark(document_id, original)
            name = db.get_document(original)["filename"]
        return {"id": document_id, "filename": row["filename"], "duplikat_von": name}

    def restore_duplicate(self, document_id):
        """'Kein Duplikat': Datei zurueckholen; das Dokument zaehlt wieder mit."""
        duplicates.restore(document_id)
        return {"ok": True}

    @staticmethod
    def _mark_hidden(art, rows):
        hidden = db.hidden_keys(art)
        for row in rows:
            row["ausgeblendet"] = row["key"] in hidden
        return rows

    def set_hidden(self, art, key, hidden):
        """Grau einen Eintrag aus (oder wieder ein); der Zustand bleibt gespeichert."""
        if art not in HIDEABLE:
            return {"ok": False, "error": "Unbekannter Reiter."}
        db.set_hidden(art, key, bool(hidden))
        return {"ok": True}

    def get_documents(self):
        docs = db.list_documents()
        categories = {d["id"]: d["kategorie"] for d in (consolidation.cached_documents() or [])}
        for d in docs:
            d["key"] = str(d["id"])
            d["kategorie"] = categories.get(d["id"], "")
        return self._mark_hidden("dokumente", docs)

    def set_document_category(self, document_id, kategorie):
        """Eigene Kategorie fuer ein Dokument; ein leerer Name oder die automatische Kategorie stellt den Normalzustand her."""
        kategorie = (kategorie or "").strip()
        automatic = {d["id"]: d["kategorie_automatisch"] for d in (consolidation.cached_documents() or [])}
        if kategorie == automatic.get(document_id):
            kategorie = ""
        db.set_manual_category(document_id, kategorie)
        return {"ok": True}

    def get_export_options(self):
        """Kategorien (mit Anzahl) und gespeicherte Patientenangaben fuer den Export-Reiter."""
        result = consolidation.current_documents()
        return {
            "kategorien": result["kategorien"],
            "error": result.get("error"),
            "patient_name": db.get_setting("patient_name"),
            "geburtsdatum": db.get_setting("geburtsdatum"),
        }

    def export_summary(self, opts):
        """Erstellt die Zusammenfassung als PDF; Ziel waehlt der Benutzer im Speichern-Dialog."""
        opts = dict(opts or {})
        name = (opts.get("patient_name") or "").strip()
        born = (opts.get("geburtsdatum") or "").strip()
        if born and not re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}", born):
            return {"ok": False, "error": "Das Geburtsdatum bitte als TT.MM.JJJJ eingeben."}
        db.set_setting("patient_name", name)
        db.set_setting("geburtsdatum", born)

        docs = consolidation.current_documents()
        diagnoses = consolidation.current_diagnoses() if opts.get("diagnosen") else {}
        medication = consolidation.current_medication() if opts.get("medikation") else {}
        therapies = consolidation.current_therapies() if opts.get("therapien") else {}
        hidden_docs = db.hidden_keys("dokumente")
        for d in docs["dokumente"]:
            d["ausgeblendet"] = d["key"] in hidden_docs
        if diagnoses:
            self._mark_hidden("diagnosen", diagnoses["diagnosen"])
        if medication:
            self._mark_hidden("medikation", medication["dauermedikation"])
        if therapies:
            self._mark_hidden("therapien", therapies["offen"] + therapies["durchgefuehrt"])
        for result in (docs, diagnoses, medication, therapies):
            if result.get("error"):
                return {"ok": False, "error": result["error"]}

        selection = summary.select(opts, docs, diagnoses, medication, therapies)
        if not any(selection.values()):
            return {"ok": False, "error": "Mit dieser Auswahl gibt es nichts zu exportieren."}

        report = None
        if opts.get("layout") == "bericht":
            try:
                report = claude_client.write_report(summary.report_payload(selection, opts))
            except Exception as exc:
                return {"ok": False, "error": f"Der Bericht konnte nicht formuliert werden: {exc}"}

        def link_for(row):
            path = documents.resolve(documents.DOCUMENTS_DIR / row["dateiname"])
            return path.as_uri() if path else None

        model = summary.compose(selection, opts, date.today(), report, link_for)
        default_name = f"{'Bericht' if opts.get('layout') == 'bericht' else 'Zusammenfassung'}_{date.today().isoformat()}.pdf"
        target = webview.windows[0].create_file_dialog(webview.SAVE_DIALOG, save_filename=default_name, file_types=("PDF (*.pdf)",))
        if not target:
            return {"ok": True, "cancelled": True}
        target = Path(target if isinstance(target, str) else target[0])
        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")
        try:
            export_pdf.render(model, target)
        except OSError as exc:
            return {"ok": False, "error": f"Die Datei konnte nicht gespeichert werden: {exc}"}
        return {"ok": True, "path": str(target)}

    def open_export(self, path):
        documents.open_file(path)
        return {"ok": True}

    def get_diagnoses(self):
        result = consolidation.current_diagnoses()
        self._mark_hidden("diagnosen", result["diagnosen"])
        return result

    def get_medications(self):
        result = consolidation.current_medication()
        self._mark_hidden("medikation", result["dauermedikation"])
        return result

    def get_therapies(self):
        result = consolidation.current_therapies()
        self._mark_hidden("therapien", result["offen"] + result["durchgefuehrt"])
        return result

    def delete_document(self, document_id):
        duplicates.release(document_id)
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
            answer = claude_client.chat_query(question, context_text, history, chat.TOOLS, chat.run_tool)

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
