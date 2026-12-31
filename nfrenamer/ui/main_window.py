"""Main review window with table editing, preview, and safe rename controls."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pymupdf
from PySide6.QtCore import Qt, QThreadPool, Slot
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nfrenamer.cli import plan_renames, write_csv
from nfrenamer.llm.config import LLMSettings, load_settings
from nfrenamer.models import DocumentResult, RowStatus
from nfrenamer.renamer.naming import build_filename
from nfrenamer.renamer.undo import apply_renames, undo_last_batch
from nfrenamer.ui.llm_dialog import LLMSettingsDialog
from nfrenamer.ui.model_library_dialog import ModelLibraryDialog
from nfrenamer.ui.workers import AIReanalysisWorker, ScanWorker

COL_FILE = 0
COL_TYPE = 1
COL_ISSUER = 2
COL_TOTAL = 3
COL_DATE = 4
COL_TIME = 5
COL_NAME = 6
COL_SOURCE = 7
COL_CONFIDENCE = 8
COL_STATUS = 9
COL_AI_TYPE = 10
COL_AI_DATE = 11
COL_AI_TIME = 12
TABLE_HEADERS = [
    "Arquivo",
    "Tipo",
    "Emitente",
    "Valor",
    "Data",
    "Hora",
    "Nome proposto",
    "Fonte da data",
    "Confiança",
    "Status",
    "Tipo IA",
    "Data IA",
    "Hora IA",
]


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("NF Renamer")
        self.resize(1500, 850)
        self._results: list[DocumentResult] = []
        self._worker: ScanWorker | None = None
        self._ai_worker: AIReanalysisWorker | None = None
        self._settings_load_error: str | None = None
        try:
            self._llm_settings: LLMSettings = load_settings()
        except Exception as exc:
            self._llm_settings = LLMSettings()
            self._settings_load_error = str(exc)
        self._preview_pixmap = QPixmap()
        self._loading_table = False
        self._pool = QThreadPool.globalInstance()
        self._build_ui()

    def _build_ui(self) -> None:
        root = QWidget(self)
        layout = QVBoxLayout(root)

        folder_row = QHBoxLayout()
        self.folder_label = QLabel("Pasta: nenhuma selecionada")
        self.open_folder_button = QPushButton("Abrir pasta")
        self.process_button = QPushButton("Processar")
        self.model_library_button = QPushButton("Biblioteca de modelos")
        self.cancel_button = QPushButton("Cancelar")
        self.cancel_button.setEnabled(False)
        folder_row.addWidget(self.folder_label, 1)
        folder_row.addWidget(self.open_folder_button)
        folder_row.addWidget(self.process_button)
        folder_row.addWidget(self.model_library_button)
        folder_row.addWidget(self.cancel_button)
        layout.addLayout(folder_row)

        action_row = QHBoxLayout()
        self.filter_combo = QComboBox()
        self.filter_combo.addItems(["Todos", "Precisa de revisão", "Erros", "OK"])
        self.reanalyze_button = QPushButton("Reanalisar com IA")
        self.reanalyze_button.setEnabled(False)
        self.configure_llm_button = QPushButton("Configurar IA local")
        self.confirm_button = QPushButton("Confirmar seleção")
        self.apply_button = QPushButton("Aplicar renomeação")
        self.undo_button = QPushButton("Desfazer último lote")
        self.export_button = QPushButton("Exportar CSV")
        action_row.addWidget(QLabel("Filtro:"))
        action_row.addWidget(self.filter_combo)
        action_row.addStretch(1)
        for button in (
            self.reanalyze_button,
            self.configure_llm_button,
            self.confirm_button,
            self.apply_button,
            self.undo_button,
            self.export_button,
        ):
            action_row.addWidget(button)
        layout.addLayout(action_row)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.table = QTableWidget(0, len(TABLE_HEADERS))
        self.table.setHorizontalHeaderLabels(TABLE_HEADERS)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setMinimumSectionSize(90)
        splitter.addWidget(self.table)

        preview_panel = QWidget()
        preview_layout = QVBoxLayout(preview_panel)
        self.preview_title = QLabel("Selecione uma linha para visualizar o documento")
        self.preview_title.setWordWrap(True)
        self.preview_area = QScrollArea()
        self.preview_area.setWidgetResizable(True)
        self.preview_label = QLabel("Prévia")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_area.setWidget(self.preview_label)
        zoom_row = QHBoxLayout()
        zoom_row.addWidget(QLabel("Zoom"))
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(50, 300)
        self.zoom_slider.setValue(100)
        zoom_row.addWidget(self.zoom_slider, 1)
        preview_layout.addWidget(self.preview_title)
        preview_layout.addWidget(self.preview_area, 1)
        preview_layout.addLayout(zoom_row)
        splitter.addWidget(preview_panel)
        splitter.setSizes([1050, 450])
        layout.addWidget(splitter, 1)

        bottom_row = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.status_label = QLabel(self._backend_label())
        bottom_row.addWidget(self.progress, 1)
        bottom_row.addWidget(self.status_label)
        layout.addLayout(bottom_row)
        self.setCentralWidget(root)

        self.open_folder_button.clicked.connect(self._choose_folder)
        self.process_button.clicked.connect(self._start_scan)
        self.model_library_button.clicked.connect(self._open_model_library)
        self.cancel_button.clicked.connect(self._cancel_scan)
        self.filter_combo.currentIndexChanged.connect(self._apply_filter)
        self.reanalyze_button.clicked.connect(self._reanalyze_selected)
        self.configure_llm_button.clicked.connect(self._configure_llm)
        self.confirm_button.clicked.connect(self._confirm_selected)
        self.apply_button.clicked.connect(self._apply_renames)
        self.undo_button.clicked.connect(self._undo)
        self.export_button.clicked.connect(self._export_csv)
        self.table.itemSelectionChanged.connect(self._show_selected_preview)
        self.table.itemSelectionChanged.connect(self._update_ai_controls)
        self.table.itemChanged.connect(self._on_item_changed)
        self.zoom_slider.valueChanged.connect(self._render_preview)

    @Slot()
    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Selecione a pasta das notas")
        if folder:
            self.folder_label.setText(f"Pasta: {folder}")
            self.folder_label.setProperty("folder_path", folder)

    @Slot()
    def _start_scan(self) -> None:
        folder_text = self.folder_label.property("folder_path")
        if not folder_text:
            QMessageBox.information(
                self, "Selecione uma pasta", "Escolha primeiro a pasta que contém os arquivos."
            )
            return
        folder = Path(str(folder_text))
        if not folder.is_dir():
            QMessageBox.warning(
                self, "Pasta indisponível", "A pasta selecionada não está acessível."
            )
            return
        self.process_button.setEnabled(False)
        self.reanalyze_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.progress.setRange(0, 0)
        self.status_label.setText("Preparando leitura local...")
        self._worker = ScanWorker(folder, self._llm_settings)
        self._worker.signals.progress.connect(self._on_progress)
        self._worker.signals.finished.connect(self._on_scan_finished)
        self._pool.start(self._worker)

    @Slot()
    def _cancel_scan(self) -> None:
        if self._worker:
            self._worker.cancel()
            self.status_label.setText("Cancelando depois do arquivo atual...")

    @Slot(int, int, str)
    def _on_progress(self, current: int, total: int, filename: str) -> None:
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(current)
        self.status_label.setText(f"Lendo {current}/{total}: {filename}")

    @Slot(object, bool)
    def _on_scan_finished(self, results: object, was_cancelled: bool) -> None:
        self._results = list(results) if isinstance(results, list) else []
        self._populate_table()
        self.process_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self.progress.setRange(0, 1)
        self.progress.setValue(1)
        prefix = "Leitura cancelada" if was_cancelled else "Leitura concluída"
        self.status_label.setText(
            f"{prefix}: {len(self._results)} documento(s). • {self._backend_label()}"
        )
        self._worker = None
        self._update_ai_controls()

    def _populate_table(self) -> None:
        self._loading_table = True
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self._results))
        for row, result in enumerate(self._results):
            values = [
                result.display_path,
                result.document_type,
                result.issuer or "",
                result.total_value or "",
                result.transaction_date.isoformat() if result.transaction_date else "",
                result.transaction_time or "",
                result.proposed_filename,
                result.date_source or "",
                "" if result.confidence is None else f"{result.confidence:.3f}",
                result.status.value,
                result.ai_document_type or "",
                result.ai_transaction_date.isoformat() if result.ai_transaction_date else "",
                result.ai_transaction_time or "",
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column in {COL_DATE, COL_TIME, COL_NAME}:
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                else:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if column == COL_FILE:
                    item.setData(Qt.ItemDataRole.UserRole, row)
                elif column == COL_STATUS and result.message:
                    item.setToolTip(result.message)
                self.table.setItem(row, column, item)
        self.table.setSortingEnabled(True)
        self._loading_table = False
        self._apply_filter()

    def _backend_label(self) -> str:
        if self._settings_load_error:
            return "OCR local • configuração da IA indisponível"
        model = self._llm_settings.fallback_model or self._llm_settings.model
        if not model:
            return "OCR local • IA local desativada"
        return f"OCR local • LM Studio: {model}"

    @Slot()
    def _configure_llm(self) -> None:
        dialog = LLMSettingsDialog(self._llm_settings, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._llm_settings = dialog.settings
            self._settings_load_error = None
            self.status_label.setText(self._backend_label())
            self._update_ai_controls()

    @Slot()
    def _open_model_library(self) -> None:
        dialog = ModelLibraryDialog(self._llm_settings, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._llm_settings = dialog.settings
            self.status_label.setText(self._backend_label())
            self._update_ai_controls()

    @Slot()
    def _update_ai_controls(self) -> None:
        has_model = bool(self._llm_settings.fallback_model or self._llm_settings.model)
        has_selection = len(self.table.selectionModel().selectedRows()) == 1
        self.reanalyze_button.setEnabled(
            has_model and has_selection and self._ai_worker is None and self._worker is None
        )

    @Slot()
    def _reanalyze_selected(self) -> None:
        selected = self.table.selectionModel().selectedRows()
        if len(selected) != 1:
            QMessageBox.information(
                self, "Selecione um documento", "Selecione uma única linha para reanalisar com IA."
            )
            return
        row = selected[0].row()
        file_item = self.table.item(row, COL_FILE)
        if file_item is None:
            return
        result_index = file_item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(result_index, int) or not 0 <= result_index < len(self._results):
            return
        if not (self._llm_settings.fallback_model or self._llm_settings.model):
            QMessageBox.information(
                self,
                "Modelo não configurado",
                "Abra ‘Configurar IA local’, carregue um modelo de visão no LM Studio "
                "e escolha o modelo.",
            )
            return
        self.reanalyze_button.setEnabled(False)
        self.process_button.setEnabled(False)
        self.status_label.setText("Reanalisando com IA local…")
        self._ai_worker = AIReanalysisWorker(
            result_index,
            self._results[result_index],
            self._llm_settings,
        )
        self._ai_worker.signals.finished.connect(self._on_ai_reanalysis_finished)
        self._pool.start(self._ai_worker)

    @Slot(int, object, str)
    def _on_ai_reanalysis_finished(self, result_index: int, result: object, error: str) -> None:
        self._ai_worker = None
        self.process_button.setEnabled(True)
        if error:
            self.status_label.setText(f"Falha na reanálise • {self._backend_label()}")
            QMessageBox.warning(self, "Reanálise não concluída", error)
            self._update_ai_controls()
            return
        if isinstance(result, DocumentResult) and 0 <= result_index < len(self._results):
            self._results[result_index] = result
            self._populate_table()
            self.status_label.setText(
                f"Reanálise concluída; confira a linha • {self._backend_label()}"
            )
        self._update_ai_controls()

    @Slot()
    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._loading_table:
            return
        file_item = self.table.item(item.row(), COL_FILE)
        if file_item is None:
            return
        result_index = file_item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(result_index, int) or not 0 <= result_index < len(self._results):
            return
        result = self._results[result_index]
        if item.column() == COL_DATE:
            try:
                result.transaction_date = date.fromisoformat(item.text().strip())
            except ValueError:
                result.status = RowStatus.REVIEW
                result.message = "Data inválida; use AAAA-MM-DD."
                self._update_status_cell(item.row(), result.status)
                return
            self._refresh_proposed_name(item.row(), result)
        elif item.column() == COL_TIME:
            try:
                parsed_time = datetime.strptime(item.text().strip(), "%H:%M").time()
            except ValueError:
                result.status = RowStatus.REVIEW
                result.message = "Hora inválida; use HH:MM."
                self._update_status_cell(item.row(), result.status)
                return
            result.transaction_time = parsed_time.strftime("%H:%M")
            self._refresh_proposed_name(item.row(), result)
        elif item.column() == COL_NAME:
            result.proposed_filename = item.text().strip()

    def _refresh_proposed_name(self, row: int, result: DocumentResult) -> None:
        if result.transaction_date is None or result.transaction_time is None:
            return
        hour, minute = (int(part) for part in result.transaction_time.split(":"))
        timestamp = datetime.combine(result.transaction_date, datetime.min.time()).replace(
            hour=hour,
            minute=minute,
        )
        result.proposed_filename = build_filename(timestamp, result.path.suffix)
        self._loading_table = True
        name_item = self.table.item(row, COL_NAME)
        if name_item is not None:
            name_item.setText(result.proposed_filename)
        self._loading_table = False

    def _update_status_cell(self, row: int, status: RowStatus) -> None:
        self._loading_table = True
        status_item = self.table.item(row, COL_STATUS)
        if status_item:
            status_item.setText(status.value)
        self._loading_table = False

    @Slot()
    def _confirm_selected(self) -> None:
        selected = self.table.selectionModel().selectedRows()
        if not selected:
            QMessageBox.information(
                self, "Selecione documentos", "Selecione as linhas que deseja confirmar."
            )
            return
        confirmed = 0
        for model_index in selected:
            row = model_index.row()
            file_item = self.table.item(row, COL_FILE)
            if file_item is None:
                continue
            result_index = file_item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(result_index, int):
                continue
            result = self._results[result_index]
            if not result.proposed_filename or result.transaction_date is None:
                continue
            result.status = RowStatus.OK
            self._update_status_cell(row, result.status)
            confirmed += 1
        QMessageBox.information(
            self,
            "Confirmação concluída",
            f"Documentos confirmados: {confirmed}.",
        )

    @Slot()
    def _apply_renames(self) -> None:
        operations = plan_renames(self._results)
        if not operations:
            QMessageBox.information(
                self, "Nada para aplicar", "Não há documentos confirmados para renomear."
            )
            self._populate_table()
            return
        preview = "\n".join(
            f"{operation.source.name} → {operation.target.name}" for operation in operations[:12]
        )
        if len(operations) > 12:
            preview += f"\n... e mais {len(operations) - 12} arquivo(s)."
        answer = QMessageBox.question(
            self,
            "Confirmar renomeação",
            (
                f"A simulação encontrou {len(operations)} renomeação(ões):"
                f"\n\n{preview}\n\nAplicar agora?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            self._populate_table()
            return
        try:
            log_path, errors = apply_renames(operations)
        except OSError as exc:
            QMessageBox.critical(self, "Falha ao renomear", f"O lote não foi concluído: {exc}")
            return
        for operation in operations:
            if operation.target.exists() and not operation.source.exists():
                for result in self._results:
                    if result.path == operation.source:
                        result.path = operation.target
        self._populate_table()
        message = f"Lote registrado em:\n{log_path}"
        if errors:
            message += "\n\nFalhas:\n" + "\n".join(errors[:8])
        QMessageBox.information(self, "Renomeação concluída", message)

    @Slot()
    def _undo(self) -> None:
        log_path, errors, restored = undo_last_batch()
        if log_path is None:
            QMessageBox.information(self, "Nada para desfazer", errors[0])
            return
        message = f"Arquivos restaurados: {restored}.\nLog: {log_path}"
        if errors:
            message += "\n\nFalhas:\n" + "\n".join(errors[:8])
        QMessageBox.information(self, "Desfazer lote", message)

    @Slot()
    def _export_csv(self) -> None:
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar resultados",
            "resultado.csv",
            "CSV (*.csv)",
        )
        if filename:
            try:
                write_csv(Path(filename), self._results)
            except OSError as exc:
                QMessageBox.critical(self, "Falha ao exportar", str(exc))
            else:
                self.status_label.setText(f"CSV salvo: {filename}")

    @Slot()
    def _apply_filter(self) -> None:
        selected = self.filter_combo.currentText()
        for row in range(self.table.rowCount()):
            status_item = self.table.item(row, COL_STATUS)
            status = status_item.text() if status_item else ""
            visible = (
                selected == "Todos"
                or (
                    selected == "Precisa de revisão"
                    and status in {RowStatus.REVIEW.value, RowStatus.IGNORE.value}
                )
                or (selected == "Erros" and status == RowStatus.ERROR.value)
                or (selected == "OK" and status == RowStatus.OK.value)
            )
            self.table.setRowHidden(row, not visible)

    @Slot()
    def _show_selected_preview(self) -> None:
        selected_rows = self.table.selectionModel().selectedRows()
        if not selected_rows:
            self._preview_pixmap = QPixmap()
            self.preview_label.setText("Prévia")
            return
        row = selected_rows[0].row()
        file_item = self.table.item(row, COL_FILE)
        if file_item is None:
            return
        result_index = file_item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(result_index, int) or not 0 <= result_index < len(self._results):
            return
        result = self._results[result_index]
        try:
            if result.path.suffix.casefold() == ".pdf" and result.page_number is not None:
                with pymupdf.open(result.path) as pdf:
                    page = pdf[result.page_number - 1]
                    pixmap = page.get_pixmap(dpi=130, alpha=False)
                    self._preview_pixmap = QPixmap()
                    self._preview_pixmap.loadFromData(pixmap.tobytes("png"))
            else:
                self._preview_pixmap = QPixmap(str(result.path))
        except Exception as exc:
            self._preview_pixmap = QPixmap()
            self.preview_label.setText(f"Não foi possível abrir a prévia: {exc}")
            return
        self.preview_title.setText(result.display_path)
        self._render_preview()

    @Slot()
    def _render_preview(self) -> None:
        if self._preview_pixmap.isNull():
            return
        viewport = self.preview_area.viewport().size()
        if viewport.width() < 20 or viewport.height() < 20:
            return
        fit_scale = min(
            viewport.width() / self._preview_pixmap.width(),
            viewport.height() / self._preview_pixmap.height(),
        )
        scale = fit_scale * self.zoom_slider.value() / 100
        target = self._preview_pixmap.size() * scale
        self.preview_label.setPixmap(
            self._preview_pixmap.scaled(
                target,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
