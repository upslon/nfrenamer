"""Background workers for scanning folders without blocking the UI."""

from __future__ import annotations

from pathlib import Path
from threading import Event

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from nfrenamer.ingest.scanner import discover_files, scan_path
from nfrenamer.models import DocumentResult, RowStatus
from nfrenamer.ocr.rapid import RapidOCREngine
from nfrenamer.pipeline import analyze_scanned_document


class ScanSignals(QObject):
    progress = Signal(int, int, str)
    finished = Signal(object, bool)


class ScanWorker(QRunnable):
    """Scan files in the Qt thread pool and return only structured results."""

    def __init__(self, folder: Path) -> None:
        super().__init__()
        self.folder = folder
        self.cancelled = Event()
        self.signals = ScanSignals()

    def cancel(self) -> None:
        self.cancelled.set()

    @Slot()
    def run(self) -> None:
        results: list[DocumentResult] = []
        was_cancelled = False
        try:
            files = discover_files(self.folder)
            engine = RapidOCREngine()
            total = len(files)
            for index, path in enumerate(files, start=1):
                if self.cancelled.is_set():
                    was_cancelled = True
                    break
                try:
                    results.extend(analyze_scanned_document(doc) for doc in scan_path(path, engine))
                except Exception as exc:
                    results.append(
                        DocumentResult(
                            path=path,
                            status=RowStatus.ERROR,
                            message=f"Falha ao processar o arquivo: {exc}",
                        )
                    )
                self.signals.progress.emit(index, total, path.name)
            was_cancelled = was_cancelled or self.cancelled.is_set()
        except Exception as exc:
            results.append(
                DocumentResult(
                    path=self.folder,
                    status=RowStatus.ERROR,
                    message=f"Falha ao iniciar a leitura da pasta: {exc}",
                )
            )
        self.signals.finished.emit(results, was_cancelled)
