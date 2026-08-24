"""Settings tab: model names, retrieval depth and chunking, saved as you type."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from docdesk.config import Settings


class SettingsPanel(QWidget):
    settings_changed = Signal()          # any value edited (already applied)
    embed_model_changed = Signal(str)    # needs a re-index of existing documents
    refresh_models_requested = Signal()

    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._loading = True

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        layout.addWidget(self._build_llm_group())
        layout.addWidget(self._build_retrieval_group())
        layout.addWidget(self._build_embedding_group())

        note = QLabel(
            "Everything stays on this machine: embeddings, the vector index and "
            "the language model all run locally. DocDesk makes no network calls "
            "except to your own Ollama server."
        )
        note.setWordWrap(True)
        note.setObjectName("privacyNote")
        layout.addWidget(note)
        layout.addStretch(1)

        self._loading = False

    # -- groups -------------------------------------------------------------
    def _build_llm_group(self) -> QGroupBox:
        group = QGroupBox("Language model (Ollama)")
        form = QFormLayout(group)

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setCurrentText(self._settings.llm_model)
        self.model_combo.currentTextChanged.connect(self._on_changed)

        row = QHBoxLayout()
        row.addWidget(self.model_combo, 1)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setToolTip("Re-read the model list from Ollama")
        self.refresh_button.clicked.connect(
            lambda: self.refresh_models_requested.emit()
        )
        row.addWidget(self.refresh_button)
        form.addRow("Model", row)

        self.url_edit = QLineEdit(self._settings.ollama_url)
        self.url_edit.editingFinished.connect(self._on_changed)
        form.addRow("Server URL", self.url_edit)

        self.temperature_spin = QDoubleSpinBox()
        self.temperature_spin.setRange(0.0, 2.0)
        self.temperature_spin.setSingleStep(0.1)
        self.temperature_spin.setValue(self._settings.temperature)
        self.temperature_spin.setToolTip("Lower is more literal and grounded")
        self.temperature_spin.valueChanged.connect(self._on_changed)
        form.addRow("Temperature", self.temperature_spin)
        return group

    def _build_retrieval_group(self) -> QGroupBox:
        group = QGroupBox("Retrieval")
        form = QFormLayout(group)

        self.top_k_spin = QSpinBox()
        self.top_k_spin.setRange(1, 20)
        self.top_k_spin.setValue(self._settings.top_k)
        self.top_k_spin.setToolTip("How many chunks are fed to the model as context")
        self.top_k_spin.valueChanged.connect(self._on_changed)
        form.addRow("Top-k chunks", self.top_k_spin)

        self.chunk_size_spin = QSpinBox()
        self.chunk_size_spin.setRange(200, 4000)
        self.chunk_size_spin.setSingleStep(100)
        self.chunk_size_spin.setValue(self._settings.chunk_size)
        self.chunk_size_spin.setToolTip("Characters per chunk; applies to new documents")
        self.chunk_size_spin.valueChanged.connect(self._on_chunk_size_changed)
        form.addRow("Chunk size", self.chunk_size_spin)

        self.overlap_spin = QSpinBox()
        self.overlap_spin.setRange(0, 2000)
        self.overlap_spin.setSingleStep(50)
        self.overlap_spin.setValue(self._settings.chunk_overlap)
        self.overlap_spin.valueChanged.connect(self._on_changed)
        form.addRow("Chunk overlap", self.overlap_spin)

        self.history_spin = QSpinBox()
        self.history_spin.setRange(0, 10)
        self.history_spin.setValue(self._settings.history_turns)
        self.history_spin.setToolTip("Earlier turns sent along for follow-up questions")
        self.history_spin.valueChanged.connect(self._on_changed)
        form.addRow("Chat memory (turns)", self.history_spin)
        return group

    def _build_embedding_group(self) -> QGroupBox:
        group = QGroupBox("Embeddings")
        form = QFormLayout(group)

        self.embed_edit = QLineEdit(self._settings.embed_model)
        self.embed_edit.editingFinished.connect(self._on_embed_changed)
        form.addRow("Model", self.embed_edit)

        hint = QLabel(
            "Each embedding model gets its own index. Switching models hides "
            "documents ingested with the previous one until you re-add them."
        )
        hint.setWordWrap(True)
        hint.setObjectName("fieldHint")
        form.addRow(hint)
        return group

    # -- reactions ----------------------------------------------------------
    def set_available_models(self, models: list[str]) -> None:
        current = self.model_combo.currentText()
        self._loading = True
        self.model_combo.clear()
        self.model_combo.addItems(models)
        self.model_combo.setCurrentText(current or (models[0] if models else ""))
        self._loading = False

    def _on_chunk_size_changed(self, value: int) -> None:
        self.overlap_spin.setMaximum(max(0, value // 2))
        self._on_changed()

    def _on_changed(self, *_args) -> None:
        if self._loading:
            return
        self._settings.llm_model = self.model_combo.currentText().strip()
        self._settings.ollama_url = self.url_edit.text().strip()
        self._settings.temperature = self.temperature_spin.value()
        self._settings.top_k = self.top_k_spin.value()
        self._settings.chunk_size = self.chunk_size_spin.value()
        self._settings.chunk_overlap = self.overlap_spin.value()
        self._settings.history_turns = self.history_spin.value()
        self._settings.sanitized().save()
        self.settings_changed.emit()

    def _on_embed_changed(self) -> None:
        if self._loading:
            return
        new_model = self.embed_edit.text().strip()
        if not new_model or new_model == self._settings.embed_model:
            self.embed_edit.setText(self._settings.embed_model)
            return
        self._settings.embed_model = new_model
        self._settings.sanitized().save()
        self.embed_model_changed.emit(new_model)
