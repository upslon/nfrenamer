"""Settings dialog for the local LM Studio connection."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from nfrenamer.llm.backend import LMStudioBackend
from nfrenamer.llm.config import LLMSettings, save_settings


class ModelListSignals(QObject):
    finished = Signal(object, str)


class ModelListWorker(QRunnable):
    """Fetch LM Studio model identifiers without blocking the dialog."""

    def __init__(self, settings: LLMSettings) -> None:
        super().__init__()
        self.settings = settings
        self.signals = ModelListSignals()

    @Slot()
    def run(self) -> None:
        try:
            models = LMStudioBackend(self.settings).list_models()
            self.signals.finished.emit(models, "")
        except Exception as exc:
            self.signals.finished.emit([], str(exc))


class LLMSettingsDialog(QDialog):
    """Edit the local LM Studio URL and selected model identifiers."""

    def __init__(self, settings: LLMSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("IA local — LM Studio")
        self.setMinimumWidth(520)
        self.settings = settings.model_copy(deep=True)
        self._worker: ModelListWorker | None = None

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.url_edit = QLineEdit(self.settings.lmstudio_url)
        self.model_combo = self._model_combo(self.settings.model)
        self.fallback_combo = self._model_combo(self.settings.fallback_model)
        form.addRow("Endereço local", self.url_edit)
        form.addRow("Modelo padrão", self.model_combo)
        form.addRow("Modelo de fallback", self.fallback_combo)
        layout.addLayout(form)

        note = QLabel(
            "O fallback precisa aceitar imagens. Ele será chamado apenas quando a leitura "
            "por regras pedir revisão ou pelo botão de reanálise."
        )
        note.setWordWrap(True)
        layout.addWidget(note)

        refresh_row = QHBoxLayout()
        self.refresh_button = QPushButton("Buscar modelos carregados")
        self.connection_label = QLabel("")
        self.connection_label.setWordWrap(True)
        refresh_row.addWidget(self.refresh_button)
        refresh_row.addWidget(self.connection_label, 1)
        layout.addLayout(refresh_row)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.refresh_button.clicked.connect(self._refresh_models)

    @staticmethod
    def _model_combo(current: str) -> QComboBox:
        combo = QComboBox()
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        if current:
            combo.addItem(current)
        return combo

    @Slot()
    def _refresh_models(self) -> None:
        self.refresh_button.setEnabled(False)
        self.connection_label.setText("Consultando o servidor local…")
        settings = self.settings.model_copy(update={"lmstudio_url": self.url_edit.text().strip()})
        self._worker = ModelListWorker(settings)
        self._worker.signals.finished.connect(self._models_loaded)
        QThreadPool.globalInstance().start(self._worker)

    @Slot(object, str)
    def _models_loaded(self, models: object, error: str) -> None:
        self.refresh_button.setEnabled(True)
        if error:
            self.connection_label.setText(
                error + " Use ‘Buscar modelos carregados’ para tentar novamente."
            )
            return
        model_ids = (
            [item for item in models if isinstance(item, str)] if isinstance(models, list) else []
        )
        if not model_ids:
            self.connection_label.setText("O LM Studio respondeu, mas não há modelos carregados.")
            return
        for combo in (self.model_combo, self.fallback_combo):
            current = combo.currentText().strip()
            combo.clear()
            combo.addItems(model_ids)
            combo.setCurrentIndex(-1)
            combo.setEditText(current)
        self.connection_label.setText(f"{len(model_ids)} modelo(s) carregado(s).")

    @Slot()
    def _save(self) -> None:
        try:
            self.settings = self.settings.model_copy(
                update={
                    "lmstudio_url": self.url_edit.text().strip(),
                    "model": self.model_combo.currentText().strip(),
                    "fallback_model": self.fallback_combo.currentText().strip(),
                }
            )
            LMStudioBackend(self.settings)
            save_settings(self.settings)
        except Exception as exc:
            QMessageBox.warning(self, "Configuração inválida", str(exc))
            return
        self.accept()
