"""Left-hand panel: add files/folders and manage the ingested document list."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from docdesk.core.library import DocumentRecord

DOC_ID_ROLE = Qt.ItemDataRole.UserRole


class DocumentsPanel(QWidget):
    add_files_requested = Signal()
    add_folder_requested = Signal()
    remove_requested = Signal(list)  # doc_ids

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.add_files_button = QPushButton("Add Files…")
        self.add_files_button.setObjectName("primaryButton")
        self.add_folder_button = QPushButton("Add Folder…")
        buttons.addWidget(self.add_files_button)
        buttons.addWidget(self.add_folder_button)
        layout.addLayout(buttons)

        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setAlternatingRowColors(True)
        self.list.setObjectName("documentList")
        layout.addWidget(self.list, 1)

        self.empty_hint = QLabel(
            "No documents yet.\nAdd PDFs or text files to start asking questions."
        )
        self.empty_hint.setObjectName("emptyHint")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint.setWordWrap(True)
        layout.addWidget(self.empty_hint)

        self.remove_button = QPushButton("Remove Selected")
        self.remove_button.setEnabled(False)
        layout.addWidget(self.remove_button)

        self.summary = QLabel()
        self.summary.setObjectName("panelSummary")
        layout.addWidget(self.summary)

        self.add_files_button.clicked.connect(lambda: self.add_files_requested.emit())
        self.add_folder_button.clicked.connect(lambda: self.add_folder_requested.emit())
        self.remove_button.clicked.connect(self._emit_remove)
        self.list.itemSelectionChanged.connect(self._sync_remove_button)

    def set_documents(self, records: list[DocumentRecord], chunk_count: int) -> None:
        self.list.clear()
        for record in records:
            item = QListWidgetItem(f"{record.name}\n{record.summary()}")
            item.setData(DOC_ID_ROLE, record.doc_id)
            tooltip = record.path
            if not record.exists_on_disk:
                tooltip += "\n(file has moved or been deleted — its text is still indexed)"
                item.setText(f"{record.name}  ⚠\n{record.summary()}")
            item.setToolTip(tooltip)
            self.list.addItem(item)

        has_docs = bool(records)
        self.list.setVisible(has_docs)
        self.empty_hint.setVisible(not has_docs)
        self.summary.setText(
            f"{len(records)} document{'s' if len(records) != 1 else ''} · "
            f"{chunk_count} indexed chunk{'s' if chunk_count != 1 else ''}"
            if has_docs
            else ""
        )
        self._sync_remove_button()

    def selected_doc_ids(self) -> list[str]:
        return [item.data(DOC_ID_ROLE) for item in self.list.selectedItems()]

    def set_busy(self, busy: bool) -> None:
        self.add_files_button.setEnabled(not busy)
        self.add_folder_button.setEnabled(not busy)
        self.remove_button.setEnabled(not busy and bool(self.list.selectedItems()))

    def _sync_remove_button(self) -> None:
        self.remove_button.setEnabled(bool(self.list.selectedItems()))

    def _emit_remove(self) -> None:
        doc_ids = self.selected_doc_ids()
        if doc_ids:
            self.remove_requested.emit(doc_ids)
