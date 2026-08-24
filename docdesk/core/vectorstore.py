"""Persistent ChromaDB vector store.

Collections are namespaced by embedding model, so switching embedding models
never mixes vectors of different dimensions in one index. A single instance is
shared between the GUI thread and worker threads, guarded by a lock.
"""
from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from docdesk.core.chunking import Chunk

BATCH_LIMIT = 256


class VectorStoreError(RuntimeError):
    """Raised when the on-disk index cannot be opened, searched or written."""


@dataclass
class Hit:
    text: str
    doc_id: str
    doc_name: str
    page: int | None
    chunk_index: int
    score: float  # 1.0 = identical, 0.0 = unrelated (cosine)

    @property
    def citation(self) -> str:
        return f"{self.doc_name}, p. {self.page}" if self.page else self.doc_name


def collection_name_for(embed_model: str) -> str:
    """Chroma names must be 3-63 chars of [a-zA-Z0-9._-] and start/end alnum."""
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", embed_model).strip("-").lower()[:40]
    digest = hashlib.sha1(embed_model.encode("utf-8")).hexdigest()[:8]
    return f"docdesk-{slug or 'default'}-{digest}"


class VectorStore:
    def __init__(self, path: Path, embed_model: str) -> None:
        self.path = Path(path)
        self.embed_model = embed_model
        self.collection_name = collection_name_for(embed_model)
        self._client: Any = None
        self._collection: Any = None
        self._lock = threading.RLock()

    def _collection_locked(self) -> Any:
        """Open the client/collection on first use. Caller must hold the lock."""
        if self._collection is not None:
            return self._collection
        try:
            import chromadb
            from chromadb.config import Settings as ChromaSettings
        except ImportError as exc:  # pragma: no cover - dependency guard
            raise VectorStoreError(
                "chromadb is not installed. Run: pip install -r requirements.txt"
            ) from exc
        try:
            self.path.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(
                path=str(self.path),
                settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True),
            )
            self._collection = self._client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"},
            )
        except Exception as exc:
            raise VectorStoreError(
                f"Could not open the vector store at {self.path}.\n\n{exc}"
            ) from exc
        return self._collection

    def open(self) -> None:
        """Eagerly open the index so failures surface before the user asks."""
        with self._lock:
            self._collection_locked()

    def add_chunks(
        self,
        doc_id: str,
        doc_name: str,
        doc_path: str,
        chunks: Sequence[Chunk],
        embeddings: Sequence[Sequence[float]],
    ) -> int:
        if not chunks:
            return 0
        if len(chunks) != len(embeddings):
            raise VectorStoreError("Chunk/embedding count mismatch during indexing.")
        ids = [f"{doc_id}:{c.index}" for c in chunks]
        metadatas = [
            {
                "doc_id": doc_id,
                "doc_name": doc_name,
                "doc_path": doc_path,
                "page": c.page if c.page is not None else -1,
                "chunk_index": c.index,
            }
            for c in chunks
        ]
        with self._lock:
            collection = self._collection_locked()
            try:
                # Chroma has a per-call batch ceiling; stay well under it.
                for start in range(0, len(ids), BATCH_LIMIT):
                    stop = start + BATCH_LIMIT
                    collection.upsert(
                        ids=ids[start:stop],
                        embeddings=[list(map(float, e)) for e in embeddings[start:stop]],
                        documents=[c.text for c in chunks[start:stop]],
                        metadatas=metadatas[start:stop],
                    )
            except Exception as exc:
                raise VectorStoreError(
                    f"Could not write '{doc_name}' to the vector store: {exc}"
                ) from exc
        return len(ids)

    def query(self, embedding: Sequence[float], top_k: int) -> list[Hit]:
        with self._lock:
            collection = self._collection_locked()
            if collection.count() == 0:
                return []
            try:
                result = collection.query(
                    query_embeddings=[list(map(float, embedding))],
                    n_results=max(1, int(top_k)),
                    include=["documents", "metadatas", "distances"],
                )
            except Exception as exc:
                raise VectorStoreError(f"Search failed: {exc}") from exc

        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        hits: list[Hit] = []
        for text, meta, distance in zip(documents, metadatas, distances):
            meta = meta or {}
            page = meta.get("page", -1)
            has_page = isinstance(page, (int, float)) and page > 0
            hits.append(
                Hit(
                    text=text or "",
                    doc_id=str(meta.get("doc_id", "")),
                    doc_name=str(meta.get("doc_name", "unknown")),
                    page=int(page) if has_page else None,
                    chunk_index=int(meta.get("chunk_index", 0)),
                    score=max(0.0, 1.0 - float(distance)),
                )
            )
        return hits

    def delete_document(self, doc_id: str) -> None:
        with self._lock:
            collection = self._collection_locked()
            try:
                collection.delete(where={"doc_id": doc_id})
            except Exception as exc:
                raise VectorStoreError(f"Could not remove document: {exc}") from exc

    def count(self) -> int:
        with self._lock:
            try:
                return int(self._collection_locked().count())
            except VectorStoreError:
                raise
            except Exception:
                return 0
