"""Import im Hintergrund: meldet Fortschritt und geschaetzte Restzeit an die Oberflaeche."""
import threading
import time
from pathlib import Path

# Erfahrungswerte (Sekunden) aus Messungen mit der Anthropic API. Die Schaetzung passt sich waehrend
# des Imports an die tatsaechliche Geschwindigkeit an.
FILE_BASE_SECONDS = 8.0
FILE_PER_MB_SECONDS = 3.0
FINISH_SECONDS = 10.0  # Diagnosen, Medikation und Therapien werden parallel zusammengefuehrt
MIN_REMAINING_FRACTION = 0.15  # dauert etwas laenger als erwartet, bleibt die Restzeit knapp ueber 0


class Cancelled(Exception):
    """Wird von der Importfunktion geworfen, wenn der Import abgebrochen wurde; nichts wurde gespeichert."""


class Estimator:
    def __init__(self, sizes):
        self._sizes = list(sizes)
        self._ratios = []

    def _base(self, index):
        return FILE_BASE_SECONDS + FILE_PER_MB_SECONDS * self._sizes[index] / 1_000_000

    @property
    def factor(self):
        if not self._ratios:
            return 1.0
        return min(max(sum(self._ratios) / len(self._ratios), 0.25), 8.0)

    def file_seconds(self, index):
        return self._base(index) * self.factor

    def finish_seconds(self):
        return FINISH_SECONDS * self.factor

    def record(self, index, seconds):
        self._ratios.append(seconds / self._base(index))


class ImportJob:
    def __init__(self, paths, import_one, finish=None, clock=time.monotonic, sizes=None):
        self._paths = list(paths)
        self._import_one = import_one
        self._finish = finish
        self._clock = clock
        self._lock = threading.Lock()
        self._estimator = Estimator(sizes if sizes is not None else [self._size(p) for p in self._paths])

        self._phase = "wartet"  # wartet -> datei -> zusammenfuehren -> fertig
        self._index = 0
        self._started = None
        self._file_start = None
        self._finish_start = None
        self._imported = []
        self._errors = []
        self._cancelled = False

    @staticmethod
    def _size(path):
        try:
            return Path(path).stat().st_size
        except OSError:
            return 0

    @property
    def finished(self):
        return self._phase == "fertig"

    @property
    def cancelled(self):
        return self._cancelled

    def cancel(self):
        """Beendet den Import sofort aus Sicht der Oberflaeche. Eine bereits laufende Analyse wird noch
        zu Ende gefuehrt, ihr Ergebnis aber verworfen; bereits importierte Dokumente bleiben erhalten."""
        with self._lock:
            self._cancelled = True
            self._phase = "fertig"

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        with self._lock:
            self._started = self._clock()
        for index, path in enumerate(self._paths):
            with self._lock:
                if self._cancelled:
                    return
                self._index, self._phase, self._file_start = index, "datei", self._clock()
            try:
                result = self._import_one(path)
            except Cancelled:
                return
            except Exception as exc:  # Fehler pro Datei melden, den Rest weiter importieren
                with self._lock:
                    if not self._cancelled:
                        self._errors.append({"filename": Path(path).name, "error": str(exc)})
                continue
            with self._lock:
                if self._cancelled:
                    return
                self._imported.append(result)
                self._estimator.record(index, self._clock() - self._file_start)

        if self._imported and self._finish:
            with self._lock:
                if self._cancelled:
                    return
                self._phase, self._finish_start = "zusammenfuehren", self._clock()
            try:
                self._finish()
            except Exception:
                pass  # die Listen zeigen ihren Fehler selbst an
        with self._lock:
            self._phase = "fertig"

    def _remaining(self, now):
        est = self._estimator
        if self._phase == "wartet":
            return sum(est.file_seconds(i) for i in range(len(self._paths))) + est.finish_seconds()
        if self._phase == "zusammenfuehren":
            expected = est.finish_seconds()
            return max(expected - (now - self._finish_start), expected * MIN_REMAINING_FRACTION)
        expected = est.file_seconds(self._index)
        remaining = max(expected - (now - self._file_start), expected * MIN_REMAINING_FRACTION)
        remaining += sum(est.file_seconds(i) for i in range(self._index + 1, len(self._paths)))
        return remaining + (est.finish_seconds() if self._finish else 0)

    def snapshot(self):
        with self._lock:
            now = self._clock()
            base = {
                "total": len(self._paths),
                "index": self._index + 1,
                "filename": Path(self._paths[self._index]).name if self._paths else "",
                "imported": list(self._imported),
                "errors": list(self._errors),
                "cancelled": self._cancelled,
            }
            if self._phase == "fertig":
                return {**base, "finished": True, "phase": "fertig", "percent": 100, "remaining_seconds": 0}

            remaining = self._remaining(now)
            elapsed = (now - self._started) if self._started is not None else 0.0
            percent = min(elapsed / (elapsed + remaining) * 100, 99) if elapsed else 0
            return {**base, "finished": False, "phase": self._phase,
                    "percent": round(percent, 1), "remaining_seconds": remaining}
