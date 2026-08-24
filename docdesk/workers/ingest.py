"""Background ingestion: load -> chunk -> embed -> store, off the GUI thread."""
from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot

from docdesk.config import Settings
from docdesk.core.chunking import chunk_pages
from docdesk.core.embeddings import Embedder, EmbeddingError
from docdesk.core.library import DocumentRecord, make_doc_id
from docdesk.core.loaders import DocumentLoadError, load_document
from docdesk.core.vectorstore import VectorStore, VectorStoreError


class IngestWorker(QObject):
    """Lives on a QThread; talks to the GUI only through signals."""

    progress = Signal(int, str)            # 0-100, status message
    document_ready = Signal(object)        # DocumentRecord
    document_failed = Signal(str, str)     # filename, reason
    finished = Signal(int, int)            # succeeded, failed
    fatal = Signal(str)                    # aborts the whole run

    def __init__(
        self,
        paths: list[str],
        settings: Settings,
        store: VectorStore,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._paths = list(paths)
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
        total = len(self._paths)
        succeeded = failed = 0
        embedder = Embedder(self._settings.embed_model)

        try:
            self.progress.emit(0, f"Loading embedding model {self._settings.embed_model}…")
            embedder.load()
        except EmbeddingError as exc:
            self.fatal.emit(str(exc))
            self.finished.emit(0, total)
            return

        for position, raw_path in enumerate(self._paths):
            if self.cancelled:
                break
            path = Path(raw_path)
            base = int(position / total * 100)
            span = int(100 / total)
            self.progress.emit(base, f"Reading {path.name} ({position + 1}/{total})…")
            try:
                record = self._ingest_one(path, embedder, base, span)
            except (DocumentLoadError, EmbeddingError, VectorStoreError) as exc:
                failed += 1
                self.document_failed.emit(path.name, str(exc))
                continue
            except Exception as exc:  # unexpected: report, keep going
                failed += 1
                self.document_failed.emit(path.name, f"Unexpected error: {exc}")
                continue
            if record is None:
                continue  # cancelled mid-file
            succeeded += 1
            self.document_ready.emit(record)

        message = "Cancelled." if self.cancelled else "Done."
        self.progress.emit(100, message)
        self.finished.emit(succeeded, failed)

    # -- one document -------------------------------------------------------
    def _ingest_one(
        self, path: Path, embedder: Embedder, base: int, span: int
    ) -> DocumentRecord | None:
        pages = load_document(path)
        if self.cancelled:
            return None

        self.progress.emit(base, f"Chunking {path.name}…")
        chunks = chunk_pages(
            pages, self._settings.chunk_size, self._settings.chunk_overlap
        )
        if not chunks:
            raise DocumentLoadError(f"{path.name} produced no usable text chunks.")

        def on_batch(done: int, total_chunks: int) -> None:
            share = int(span * (done / max(1, total_chunks)))
            self.progress.emit(
                min(99, base + share),
                f"Embedding {path.name} — {done}/{total_chunks} chunks",
            )

        embeddings = embedder.encode(
            [c.text for c in chunks],
            progress_cb=on_batch,
            should_cancel=lambda: self.cancelled,
        )
        if self.cancelled or len(embeddings) != len(chunks):
            return None

        self.progress.emit(min(99, base + span), f"Indexing {path.name}…")
        doc_id = make_doc_id(path, self._settings.embed_model)
        # Re-adding a file replaces its old vectors rather than duplicating them.
        self._store.delete_document(doc_id)
        self._store.add_chunks(
            doc_id=doc_id,
            doc_name=path.name,
            doc_path=str(path.resolve()),
            chunks=chunks,
            embeddings=embeddings,
        )

        numbered = [p.number for p in pages if p.number]
        return DocumentRecord(
            doc_id=doc_id,
            name=path.name,
            path=str(path.resolve()),
            pages=len(numbered) if numbered else 1,
            chunks=len(chunks),
            size_bytes=path.stat().st_size,
            added_at=datetime.now().isoformat(timespec="seconds"),
            embed_model=self._settings.embed_model,
            chunk_size=self._settings.chunk_size,
        )
