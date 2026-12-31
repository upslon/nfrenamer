"""Read-only model inventory and local model test dialog."""

from __future__ import annotations

from time import perf_counter

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nfrenamer.llm.backend import LMStudioBackend
from nfrenamer.llm.config import LLMSettings, save_settings
from nfrenamer.llm.model_library import (
    ModelEntry,
    ModelInventory,
    mark_loaded_models,
    scan_model_folders,
    suggested_model_folders,
)
from nfrenamer.ui.ai_image import encode_test_receipt


class ModelLibrarySignals(QObject):
    progress = Signal(int, int, str)
    finished = Signal(object, str)


class ModelLibraryWorker(QRunnable):
    """Scan configured model directories away from the UI thread."""

    def __init__(self, folders: list[str], settings: LLMSettings) -> None:
        super().__init__()
        self.folders = folders
        self.settings = settings.model_copy(deep=True)
        self.signals = ModelLibrarySignals()

    @Slot()
    def run(self) -> None:
        try:
            inventory = scan_model_folders(
                self.folders,
                self.settings.backend,
                lambda current, total, item: self.signals.progress.emit(current, total, item),
            )
            if self.settings.backend == "lmstudio":
                try:
                    loaded = LMStudioBackend(self.settings).list_models(timeout_s=5)
                except Exception as exc:
                    inventory = ModelInventory(
                        inventory.entries,
                        inventory.warnings + (f"Modelos carregados não consultados: {exc}",),
                    )
                else:
                    inventory = mark_loaded_models(inventory, loaded)
            self.signals.finished.emit(inventory, "")
        except Exception as exc:
            self.signals.finished.emit(None, str(exc))


class ModelTestSignals(QObject):
    finished = Signal(str, str, float)


class ModelTestWorker(QRunnable):
    """Run the synthetic receipt test against the configured LM Studio model."""

    def __init__(self, settings: LLMSettings, model: str) -> None:
        super().__init__()
        self.settings = settings.model_copy(deep=True)
        self.model = model
        self.signals = ModelTestSignals()

    @Slot()
    def run(self) -> None:
        try:
            image = encode_test_receipt(self.settings.max_image_side)
            started = perf_counter()
            result = LMStudioBackend(self.settings).extract(image, self.model)
            elapsed = perf_counter() - started
            self.signals.finished.emit(result.model_dump_json(indent=2), "", elapsed)
        except Exception as exc:
            self.signals.finished.emit("", str(exc), 0.0)


class ModelLibraryDialog(QDialog):
    """Manage model folders and inspect locally available model files."""

    def __init__(self, settings: LLMSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Biblioteca de modelos locais")
        self.resize(1220, 760)
        self.settings = settings.model_copy(deep=True)
        self._scan_worker: ModelLibraryWorker | None = None
        self._test_worker: ModelTestWorker | None = None

        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Pastas de modelos — leitura somente; os arquivos não são movidos nem alterados."
            )
        )
        self.folder_list = QListWidget()
        self.folder_list.addItems(self.settings.model_folders)
        layout.addWidget(self.folder_list)

        folder_actions = QHBoxLayout()
        self.add_folder_button = QPushButton("Adicionar pasta…")
        self.remove_folder_button = QPushButton("Remover selecionada")
        self.suggestion_combo = QComboBox()
        self.add_suggestion_button = QPushButton("Adicionar sugestão")
        self._refresh_suggestions()
        folder_actions.addWidget(self.add_folder_button)
        folder_actions.addWidget(self.remove_folder_button)
        folder_actions.addWidget(self.suggestion_combo, 1)
        folder_actions.addWidget(self.add_suggestion_button)
        layout.addLayout(folder_actions)

        scan_row = QHBoxLayout()
        self.scan_button = QPushButton("Reanalisar pastas")
        self.test_button = QPushButton("Testar modelo")
        self.test_button.setEnabled(bool(self.settings.fallback_model or self.settings.model))
        self.scan_status = QLabel("Adicione ou reanalise as pastas para listar modelos.")
        self.scan_status.setWordWrap(True)
        scan_row.addWidget(self.scan_button)
        scan_row.addWidget(self.test_button)
        scan_row.addWidget(self.scan_status, 1)
        layout.addLayout(scan_row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels(
            [
                "Modelo",
                "Formato",
                "Tamanho",
                "Quantização",
                "Visão",
                "VRAM estimada",
                "Cabe em 16 GB",
                "Origem",
                "Backend compatível",
                "LM Studio",
            ]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.add_folder_button.clicked.connect(self._add_folder)
        self.remove_folder_button.clicked.connect(self._remove_folder)
        self.add_suggestion_button.clicked.connect(self._add_suggestion)
        self.scan_button.clicked.connect(self._scan)
        self.test_button.clicked.connect(self._test_model)

    def _refresh_suggestions(self) -> None:
        configured = {
            self.folder_list.item(index).text().casefold()
            for index in range(self.folder_list.count())
        }
        suggestions = [
            path for path in suggested_model_folders() if path.casefold() not in configured
        ]
        self.suggestion_combo.clear()
        self.suggestion_combo.addItems(suggestions)
        self.add_suggestion_button.setEnabled(bool(suggestions))

    @Slot()
    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Adicionar pasta de modelos")
        if folder:
            self._append_folder(folder)

    @Slot()
    def _remove_folder(self) -> None:
        row = self.folder_list.currentRow()
        if row >= 0:
            self.folder_list.takeItem(row)
            self._refresh_suggestions()

    @Slot()
    def _add_suggestion(self) -> None:
        folder = self.suggestion_combo.currentText()
        if folder:
            self._append_folder(folder)

    def _append_folder(self, folder: str) -> None:
        normalized = folder.casefold().rstrip("\\/")
        existing = {
            self.folder_list.item(index).text().casefold().rstrip("\\/")
            for index in range(self.folder_list.count())
        }
        if normalized not in existing:
            self.folder_list.addItem(folder)
        self._refresh_suggestions()

    @Slot()
    def _scan(self) -> None:
        folders = [self.folder_list.item(index).text() for index in range(self.folder_list.count())]
        self.scan_button.setEnabled(False)
        self.progress.setRange(0, 0)
        self.scan_status.setText("Analisando arquivos de modelos localmente…")
        self._scan_worker = ModelLibraryWorker(folders, self.settings)
        self._scan_worker.signals.progress.connect(self._scan_progress)
        self._scan_worker.signals.finished.connect(self._scan_finished)
        QThreadPool.globalInstance().start(self._scan_worker)

    @Slot(int, int, str)
    def _scan_progress(self, current: int, total: int, item: str) -> None:
        if total <= 0:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, total)
            self.progress.setValue(current)
        self.scan_status.setText(f"Analisando {current}/{total}: {item}")

    @Slot(object, str)
    def _scan_finished(self, inventory: object, error: str) -> None:
        self._scan_worker = None
        self.scan_button.setEnabled(True)
        self.progress.setRange(0, 1)
        self.progress.setValue(1)
        if error:
            self.scan_status.setText(error)
            return
        if not isinstance(inventory, ModelInventory):
            self.scan_status.setText("A varredura terminou sem resultado válido.")
            return
        self._populate_models(inventory.entries)
        if inventory.warnings:
            self.scan_status.setText(
                f"{len(inventory.entries)} modelo(s); {len(inventory.warnings)} aviso(s). "
                + " | ".join(inventory.warnings[:3])
            )
        else:
            self.scan_status.setText(f"{len(inventory.entries)} modelo(s) encontrado(s).")

    def _populate_models(self, entries: tuple[ModelEntry, ...]) -> None:
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            fit = "Sim" if entry.fits_vram else "Não"
            compatible = (
                "Sim"
                if entry.compatible_with_active_backend
                else "Não"
                if entry.compatible_with_active_backend is not None
                else "A validar"
            )
            loaded = (
                "Carregado"
                if entry.loaded_in_active_backend
                else "Não listado"
                if entry.loaded_in_active_backend is False
                else "Não consultado"
            )
            values = [
                entry.name,
                entry.format,
                f"{entry.size_gib:.2f} GiB",
                entry.quantization or "—",
                "Sim"
                if entry.supports_vision is True
                else "Não"
                if entry.supports_vision is False
                else "A validar",
                f"{entry.estimated_vram_gib:.2f} GiB",
                fit,
                entry.source_folder,
                f"{entry.compatible_backend} • {compatible}",
                loaded,
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(entry.source_path if column in {0, 7} else value)
                self.table.setItem(row, column, item)
        self.table.setSortingEnabled(True)

    @Slot()
    def _test_model(self) -> None:
        model = self.settings.fallback_model or self.settings.model
        if not model:
            QMessageBox.information(
                self,
                "Modelo não configurado",
                "Escolha um modelo no botão ‘Configurar IA local’ antes de testar.",
            )
            return
        self.test_button.setEnabled(False)
        self.scan_status.setText("Testando o modelo com um cupom fictício…")
        self._test_worker = ModelTestWorker(self.settings, model)
        self._test_worker.signals.finished.connect(self._test_finished)
        QThreadPool.globalInstance().start(self._test_worker)

    @Slot(str, str, float)
    def _test_finished(self, json_result: str, error: str, elapsed: float) -> None:
        self.test_button.setEnabled(True)
        if error:
            self.scan_status.setText("Teste do modelo não concluído.")
            QMessageBox.warning(self, "Teste do modelo", error)
            return
        self.scan_status.setText(f"Teste concluído em {elapsed:.2f} s.")
        QMessageBox.information(
            self,
            "Teste do modelo",
            f"Tempo: {elapsed:.2f} s\n\nJSON retornado:\n{json_result}",
        )
        self._test_worker = None

    @Slot()
    def _save(self) -> None:
        folders = [self.folder_list.item(index).text() for index in range(self.folder_list.count())]
        try:
            self.settings = self.settings.model_copy(update={"model_folders": folders})
            save_settings(self.settings)
        except Exception as exc:
            QMessageBox.warning(self, "Configuração não salva", str(exc))
            return
        self.accept()
