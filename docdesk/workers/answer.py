"""Background question answering: embed -> retrieve -> stream from Ollama."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal, Slot

from docdesk.config import Settings
from docdesk.core import rag
from docdesk.core.embeddings import Embedder, EmbeddingError
from docdesk.core.llm import OllamaClient, OllamaError
from docdesk.core.vectorstore import VectorStore, VectorStoreError


class AnswerWorker(QObject):
    """Emits retrieval sources first, then answer fragments as they stream in."""

    status = Signal(str)
    sources = Signal(list)     # list[Hit], emitted once retrieval completes
    fragment = Signal(str)     # incremental answer text
    failed = Signal(str, str)  # title, detail  -> shown in a dialog
    finished = Signal()

    def __init__(
        self,
        question: str,
        history: list[tuple[str, str]],
        settings: Settings,
        store: VectorStore,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._question = question
        self._history = history
        self._settings = settings
        self._store = store
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    @Slot()
    def run(self) -> None:
        try:
            hits = self._retrieve()
        except EmbeddingError as exc:
            self.failed.emit("Embedding model unavailable", str(exc))
            self.finished.emit()
            return
        except VectorStoreError as exc:
            self.failed.emit("Vector store error", str(exc))
            self.finished.emit()
            return

        if self.cancelled:
            self.finished.emit()
            return

        if not hits:
            self.fragment.emit(rag.NO_CONTEXT_ANSWER)
            self.finished.emit()
            return

        self.sources.emit(hits)
        self.status.emit(f"Asking {self._settings.llm_model}…")

        client = OllamaClient(self._settings.ollama_url, self._settings.request_timeout)
        messages = rag.build_messages(self._question, hits, self._history)
        try:
            streamed = False
            for fragment in client.chat_stream(
                model=self._settings.llm_model,
                messages=messages,
                temperature=self._settings.temperature,
                should_cancel=lambda: self.cancelled,
            ):
                streamed = True
                self.fragment.emit(fragment)
            if not streamed and not self.cancelled:
                self.fragment.emit("(The model returned an empty response.)")
        except OllamaError as exc:
            self.failed.emit("Ollama", str(exc))
        except Exception as exc:  # never let a worker exception kill the app
            self.failed.emit("Unexpected error", str(exc))
        finally:
            self.finished.emit()

    def _retrieve(self):
        self.status.emit("Searching your documents…")
        embedder = Embedder(self._settings.embed_model)
        query_vector = embedder.encode_one(self._question)
        if self.cancelled:
            return []
        return self._store.query(query_vector, self._settings.top_k)


class OllamaProbeWorker(QObject):
    """One-shot connectivity check so the GUI never blocks on a socket."""

    result = Signal(bool, list, str)  # available, model names, error message

    def __init__(self, base_url: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._base_url = base_url

    @Slot()
    def run(self) -> None:
        try:
            models = OllamaClient(self._base_url).list_models()
            self.result.emit(True, models, "")
        except OllamaError as exc:
            self.result.emit(False, [], str(exc))
