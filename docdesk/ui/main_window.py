"""The DocDesk main window: document library, chat panel, settings, threads."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QThread, QUrl, Qt, Signal
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from docdesk.config import Settings, app_data_dir, manifest_path, vector_store_dir
from docdesk.core import rag
from docdesk.core.library import Library
from docdesk.core.loaders import FILE_DIALOG_FILTER, is_supported
from docdesk.core.vectorstore import VectorStore, VectorStoreError
from docdesk.ui.chat import ChatView, MessageBubble
from docdesk.ui.documents import DocumentsPanel
from docdesk.ui.settings_panel import SettingsPanel
from docdesk.workers.answer import AnswerWorker, OllamaProbeWorker
from docdesk.workers.ingest import IngestWorker

MAX_FOLDER_FILES = 500


def plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


class QuestionInput(QPlainTextEdit):
    """Enter sends the question; Shift+Enter inserts a newline."""

    submitted = Signal()

    def keyPressEvent(self, event) -> None:
        is_enter = event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        shift_held = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if is_enter and not shift_held:
            self.submitted.emit()
            return
        super().keyPressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = Settings.load().sanitized()
        self.library = Library(manifest_path())
        self.store = VectorStore(vector_store_dir(), self.settings.embed_model)

        self._ingest_thread: QThread | None = None
        self._ingest_worker: IngestWorker | None = None
        self._answer_thread: QThread | None = None
        self._answer_worker: AnswerWorker | None = None
        self._probe_thread: QThread | None = None
        self._probe_worker: OllamaProbeWorker | None = None

        self._history: list[tuple[str, str]] = []
        self._current_bubble: MessageBubble | None = None
        self._current_question = ""
        self._answer_failed = False
        self._ingest_failures: list[tuple[str, str]] = []

        self.setWindowTitle("DocDesk - local document assistant")
        self.resize(1180, 780)
        self._build_ui()
        self._build_menu()
        self.refresh_documents()
        self.probe_ollama()
        self.chat.add_notice(
            "DocDesk runs entirely on this machine. Add documents on the left, "
            "then ask a question below."
        )

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        splitter = QSplitter(Qt.Orientation.Horizontal)

        self.side_tabs = QTabWidget()
        self.side_tabs.setObjectName("sidePanel")
        self.documents_panel = DocumentsPanel()
        self.settings_panel = SettingsPanel(self.settings)
        self.side_tabs.addTab(self.documents_panel, "Documents")
        self.side_tabs.addTab(self.settings_panel, "Settings")
        splitter.addWidget(self.side_tabs)

        splitter.addWidget(self._build_chat_side())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([360, 820])
        self.setCentralWidget(splitter)

        self._build_status_bar()

        self.documents_panel.add_files_requested.connect(self.choose_files)
        self.documents_panel.add_folder_requested.connect(self.choose_folder)
        self.documents_panel.remove_requested.connect(self.remove_documents)
        self.settings_panel.refresh_models_requested.connect(self.probe_ollama)
        self.settings_panel.embed_model_changed.connect(self.on_embed_model_changed)

    def _build_chat_side(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.chat = ChatView()
        layout.addWidget(self.chat, 1)

        composer = QWidget()
        composer.setObjectName("composer")
        composer_layout = QVBoxLayout(composer)
        composer_layout.setContentsMargins(16, 12, 16, 12)
        composer_layout.setSpacing(8)

        self.question_input = QuestionInput()
        self.question_input.setObjectName("questionInput")
        self.question_input.setPlaceholderText(
            "Ask a question about your documents...  "
            "(Enter to send, Shift+Enter for a new line)"
        )
        self.question_input.setFixedHeight(78)
        self.question_input.submitted.connect(self.ask_question)
        composer_layout.addWidget(self.question_input)

        buttons = QHBoxLayout()
        self.clear_chat_button = QPushButton("Clear Chat")
        self.clear_chat_button.clicked.connect(self.clear_chat)
        buttons.addWidget(self.clear_chat_button)
        buttons.addStretch(1)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.stop_answer)
        buttons.addWidget(self.stop_button)
        self.ask_button = QPushButton("Ask")
        self.ask_button.setObjectName("askButton")
        self.ask_button.setDefault(True)
        self.ask_button.clicked.connect(self.ask_question)
        buttons.addWidget(self.ask_button)
        composer_layout.addLayout(buttons)

        layout.addWidget(composer)
        return container

    def _build_status_bar(self) -> None:
        bar = self.statusBar()
        self.ollama_label = QLabel("Checking Ollama...")
        self.ollama_label.setObjectName("statusIdle")
        bar.addWidget(self.ollama_label)

        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("statusIdle")
        bar.addWidget(self.status_label, 1)

        self.progress = QProgressBar()
        self.progress.setFixedWidth(220)
        self.progress.setRange(0, 100)
        self.progress.hide()
        bar.addPermanentWidget(self.progress)

        self.cancel_ingest_button = QPushButton("Cancel")
        self.cancel_ingest_button.hide()
        self.cancel_ingest_button.clicked.connect(self.cancel_ingestion)
        bar.addPermanentWidget(self.cancel_ingest_button)

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        add_files = QAction("Add &Files...", self)
        add_files.setShortcut(QKeySequence.StandardKey.Open)
        add_files.triggered.connect(self.choose_files)
        file_menu.addAction(add_files)

        add_folder = QAction("Add F&older...", self)
        add_folder.triggered.connect(self.choose_folder)
        file_menu.addAction(add_folder)
        file_menu.addSeparator()

        open_data = QAction("Open &Data Folder", self)
        open_data.triggered.connect(self._open_data_folder)
        file_menu.addAction(open_data)
        file_menu.addSeparator()

        quit_action = QAction("&Quit", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        help_menu = self.menuBar().addMenu("&Help")
        about = QAction("&About DocDesk", self)
        about.triggered.connect(self.show_about)
        help_menu.addAction(about)

    def _open_data_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(app_data_dir())))

    # ------------------------------------------------------- document list
    def refresh_documents(self) -> None:
        records = self.library.for_model(self.settings.embed_model)
        chunk_count = 0
        if records:
            # Opening Chroma is slow-ish, so skip it entirely on a fresh install.
            try:
                chunk_count = self.store.count()
            except VectorStoreError as exc:
                self.show_error("Vector store", str(exc))
        self.documents_panel.set_documents(records, chunk_count)

    def choose_files(self) -> None:
        if self._ingest_thread is not None:
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Add documents",
            self.settings.last_directory or str(Path.home()),
            FILE_DIALOG_FILTER,
        )
        if paths:
            self._remember_directory(paths[0])
            self.start_ingestion(paths)

    def choose_folder(self) -> None:
        if self._ingest_thread is not None:
            return
        folder = QFileDialog.getExistingDirectory(
            self,
            "Add a folder of documents",
            self.settings.last_directory or str(Path.home()),
        )
        if not folder:
            return
        self._remember_directory(folder, is_dir=True)

        paths = [
            os.path.join(root, name)
            for root, _dirs, files in os.walk(folder)
            for name in files
            if is_supported(name)
        ]
        if not paths:
            QMessageBox.information(
                self,
                "Nothing to add",
                f"No PDF or text files were found in:\n{folder}",
            )
            return
        if len(paths) > MAX_FOLDER_FILES:
            answer = QMessageBox.question(
                self,
                "Large folder",
                f"{len(paths)} files found. Only the first {MAX_FOLDER_FILES} "
                "will be ingested in this pass.\n\nContinue?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            paths = paths[:MAX_FOLDER_FILES]
        self.start_ingestion(sorted(paths))

    def _remember_directory(self, path: str, is_dir: bool = False) -> None:
        self.settings.last_directory = path if is_dir else str(Path(path).parent)
        self.settings.save()

    def remove_documents(self, doc_ids: list[str]) -> None:
        records = [r for r in (self.library.get(d) for d in doc_ids) if r is not None]
        if not records:
            return
        listed = "\n".join(f"- {r.name}" for r in records[:10])
        if len(records) > 10:
            listed += f"\n... and {len(records) - 10} more"
        answer = QMessageBox.question(
            self,
            "Remove documents",
            f"Remove these documents from the index?\n\n{listed}\n\n"
            "The original files on disk are not touched.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            for doc_id in doc_ids:
                self.store.delete_document(doc_id)
                self.library.remove(doc_id)
        except VectorStoreError as exc:
            self.show_error("Could not remove document", str(exc))
        self.refresh_documents()
        self.set_status(f"Removed {plural(len(records), 'document')}")

    # ------------------------------------------------------------ ingestion
    def start_ingestion(self, paths: list[str]) -> None:
        if self._ingest_thread is not None:
            QMessageBox.information(
                self, "Busy", "DocDesk is still adding the previous batch."
            )
            return

        self._ingest_failures = []
        worker = IngestWorker(paths, self.settings, self.store)
        thread = QThread(self)
        worker.moveToThread(thread)

        thread.started.connect(worker.run)
        worker.progress.connect(self.on_ingest_progress)
        worker.document_ready.connect(self.on_document_ready)
        worker.document_failed.connect(self.on_document_failed)
        worker.fatal.connect(self.on_ingest_fatal)
        worker.finished.connect(self.on_ingest_finished)
        worker.finished.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self._clear_ingest_thread)

        self._ingest_worker = worker
        self._ingest_thread = thread
        self.set_busy_ingesting(True)
        thread.start()

    def cancel_ingestion(self) -> None:
        if self._ingest_worker is not None:
            self._ingest_worker.cancel()
            self.set_status("Finishing the current file, then stopping...")
            self.cancel_ingest_button.setEnabled(False)

    def on_ingest_progress(self, percent: int, message: str) -> None:
        self.progress.setValue(percent)
        self.set_status(message)

    def on_document_ready(self, record) -> None:
        self.library.add(record)
        self.refresh_documents()

    def on_document_failed(self, name: str, reason: str) -> None:
        self._ingest_failures.append((name, reason))

    def on_ingest_fatal(self, message: str) -> None:
        self.show_error("Could not start ingestion", message)

    def on_ingest_finished(self, succeeded: int, failed: int) -> None:
        self.set_busy_ingesting(False)
        self.refresh_documents()
        if succeeded:
            self.chat.add_notice(f"Added {plural(succeeded, 'document')} to the index.")
        summary = f"Added {plural(succeeded, 'document')}"
        if failed:
            summary += f", {failed} failed"
        self.set_status(summary)
        self._report_ingest_failures()

    def _report_ingest_failures(self) -> None:
        if not self._ingest_failures:
            return
        detail = "\n\n".join(f"{name}\n{reason}" for name, reason in self._ingest_failures)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Some files could not be added")
        box.setText(
            f"{plural(len(self._ingest_failures), 'file')} skipped. "
            "Everything else was indexed."
        )
        box.setDetailedText(detail)
        box.exec()
        self._ingest_failures = []

    def _clear_ingest_thread(self) -> None:
        self._ingest_thread = None
        self._ingest_worker = None

    def set_busy_ingesting(self, busy: bool) -> None:
        self.progress.setVisible(busy)
        self.progress.setValue(0)
        self.cancel_ingest_button.setVisible(busy)
        self.cancel_ingest_button.setEnabled(busy)
        self.documents_panel.set_busy(busy)

    # --------------------------------------------------------------- asking
    def ask_question(self) -> None:
        question = self.question_input.toPlainText().strip()
        if not question or self._answer_thread is not None:
            return
        if not self.library.for_model(self.settings.embed_model):
            QMessageBox.information(
                self,
                "No documents yet",
                "Add at least one PDF or text file before asking a question.",
            )
            return

        self.question_input.clear()
        self.chat.add_message("user", question)
        bubble = self.chat.add_message("assistant")
        bubble.set_status("Thinking...")
        self._current_bubble = bubble
        self._current_question = question
        self._answer_failed = False

        turns = self.settings.history_turns
        history = self._history[-turns:] if turns else []
        worker = AnswerWorker(question, history, self.settings, self.store)
        thread = QThread(self)
        worker.moveToThread(thread)

        thread.started.connect(worker.run)
        worker.status.connect(self.on_answer_status)
        worker.sources.connect(self.on_answer_sources)
        worker.fragment.connect(self.on_answer_fragment)
        worker.failed.connect(self.on_answer_failed)
        worker.finished.connect(self.on_answer_finished)
        worker.finished.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self._clear_answer_thread)

        self._answer_worker = worker
        self._answer_thread = thread
        self.set_busy_answering(True)
        thread.start()

    def stop_answer(self) -> None:
        if self._answer_worker is not None:
            self._answer_worker.cancel()
            self.set_status("Stopping...")

    def on_answer_status(self, message: str) -> None:
        self.set_status(message)
        if self._current_bubble is not None:
            self._current_bubble.set_status(message)

    def on_answer_sources(self, hits: list) -> None:
        if self._current_bubble is not None:
            self._current_bubble.set_sources(rag.format_sources(hits))

    def on_answer_fragment(self, fragment: str) -> None:
        if self._current_bubble is None:
            return
        if not self._current_bubble.text():
            self._current_bubble.set_text("")  # clear the "Thinking..." placeholder
        self.chat.append_to(self._current_bubble, fragment)

    def on_answer_failed(self, title: str, detail: str) -> None:
        self._answer_failed = True
        if self._current_bubble is not None and not self._current_bubble.text():
            self._current_bubble.set_text(f"{title}: see the dialog for details.")
        self.show_error(title, detail)

    def on_answer_finished(self) -> None:
        self.set_busy_answering(False)
        self.set_status("Ready")
        if self._current_bubble is not None and not self._answer_failed:
            # Failed turns stay out of the history so errors never become context.
            answer = self._current_bubble.text()
            if answer and self._current_question:
                self._history.append((self._current_question, answer))
        self._current_bubble = None
        self._current_question = ""

    def _clear_answer_thread(self) -> None:
        self._answer_thread = None
        self._answer_worker = None

    def set_busy_answering(self, busy: bool) -> None:
        self.ask_button.setEnabled(not busy)
        self.stop_button.setEnabled(busy)
        self.question_input.setReadOnly(busy)

    def clear_chat(self) -> None:
        self.chat.clear()
        self._history.clear()
        self.chat.add_notice("Conversation cleared.")

    # ---------------------------------------------------------- environment
    def probe_ollama(self) -> None:
        if self._probe_thread is not None:
            return
        self._set_status_style(self.ollama_label, "statusIdle", "Checking Ollama...")

        worker = OllamaProbeWorker(self.settings.ollama_url)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.result.connect(self.on_probe_result)
        worker.result.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self._clear_probe_thread)
        self._probe_worker = worker
        self._probe_thread = thread
        thread.start()

    def on_probe_result(self, available: bool, models: list, error: str) -> None:
        if available:
            self._set_status_style(
                self.ollama_label, "statusOk", f"Ollama connected ({len(models)} models)"
            )
            self.ollama_label.setToolTip("\n".join(models) or "No models pulled yet")
            self.settings_panel.set_available_models(models)
            if models and self.settings.llm_model not in models:
                self.chat.add_notice(
                    f"'{self.settings.llm_model}' is not pulled in Ollama. "
                    f"Available: {', '.join(models)}"
                )
        else:
            self._set_status_style(self.ollama_label, "statusBad", "Ollama not reachable")
            self.ollama_label.setToolTip(error)

    def _clear_probe_thread(self) -> None:
        self._probe_thread = None
        self._probe_worker = None

    def on_embed_model_changed(self, model: str) -> None:
        self.store = VectorStore(vector_store_dir(), model)
        self.refresh_documents()
        QMessageBox.information(
            self,
            "Embedding model changed",
            f"DocDesk now uses '{model}' and switched to its own index.\n\n"
            "Documents added with the previous model stay on disk but are hidden "
            "until you re-add them.",
        )

    # -------------------------------------------------------------- helpers
    def set_status(self, message: str) -> None:
        self.status_label.setText(message)

    def _set_status_style(self, label: QLabel, object_name: str, text: str) -> None:
        """Swap a status label's style class and re-polish it so QSS re-applies."""
        label.setText(text)
        label.setObjectName(object_name)
        label.style().unpolish(label)
        label.style().polish(label)

    def show_error(self, title: str, detail: str) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle(title)
        first, _, rest = detail.partition("\n")
        box.setText(first or title)
        if rest.strip():
            box.setInformativeText(rest.strip())
        box.exec()

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            "About DocDesk",
            "<h3>DocDesk</h3>"
            "<p>A private, offline document assistant.</p>"
            "<p>Your files are chunked, embedded with sentence-transformers, "
            "stored in a local ChromaDB index and answered by a local Ollama "
            "model. Nothing leaves this machine.</p>"
            f"<p><small>Data folder: {app_data_dir()}</small></p>",
        )

    def closeEvent(self, event) -> None:
        for worker in (self._ingest_worker, self._answer_worker):
            if worker is not None:
                worker.cancel()
        for thread in (self._ingest_thread, self._answer_thread, self._probe_thread):
            if thread is not None and thread.isRunning():
                thread.quit()
                thread.wait(5000)
        self.settings.save()
        super().closeEvent(event)
