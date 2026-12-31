"""Background workers for scanning folders without blocking the UI."""

from __future__ import annotations

from pathlib import Path
from threading import Event

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from nfrenamer.ingest.scanner import discover_files, scan_path
from nfrenamer.llm.config import LLMSettings
from nfrenamer.llm.service import reanalyze_document, should_use_fallback
from nfrenamer.models import DocumentResult, RowStatus
from nfrenamer.ocr.rapid import RapidOCREngine
from nfrenamer.pipeline import analyze_scanned_document
from nfrenamer.ui.ai_image import encode_document_image


class ScanSignals(QObject):
    progress = Signal(int, int, str)
    finished = Signal(object, bool)


class ScanWorker(QRunnable):
    """Scan files in the Qt thread pool and return only structured results."""

    def __init__(self, folder: Path, llm_settings: LLMSettings | None = None) -> None:
        super().__init__()
        self.folder = folder
        self.llm_settings = llm_settings or LLMSettings()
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
                    for document in scan_path(path, engine):
                        result = analyze_scanned_document(document)
                        if should_use_fallback(result, self.llm_settings):
                            try:
                                image = encode_document_image(
                                    result.path,
                                    result.page_number,
                                    self.llm_settings.max_image_side,
                                )
                                reanalyze_document(result, image, self.llm_settings)
                            except Exception as exc:
                                result.message = (
                                    f"{result.message or 'A extração por regras foi mantida.'} "
                                    f"A IA local não foi usada: {exc}"
                                )
                        results.append(result)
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


class AIReanalysisSignals(QObject):
    finished = Signal(int, object, str)


class AIReanalysisWorker(QRunnable):
    """Reanalyze one selected row without blocking the Qt interface."""

    def __init__(self, result_index: int, result: DocumentResult, settings: LLMSettings) -> None:
        super().__init__()
        self.result_index = result_index
        self.result = result.model_copy(deep=True)
        self.settings = settings.model_copy(deep=True)
        self.signals = AIReanalysisSignals()

    @Slot()
    def run(self) -> None:
        try:
            image = encode_document_image(
                self.result.path,
                self.result.page_number,
                self.settings.max_image_side,
            )
            reanalyze_document(self.result, image, self.settings)
        except Exception as exc:
            self.signals.finished.emit(self.result_index, None, str(exc))
            return
        self.signals.finished.emit(self.result_index, self.result, "")
