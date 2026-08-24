"""Local sentence-transformers embeddings, loaded lazily and cached per model."""
from __future__ import annotations

import threading
from typing import Callable, Sequence

_MODEL_CACHE: dict[str, object] = {}
_CACHE_LOCK = threading.Lock()


class EmbeddingError(RuntimeError):
    """Raised when the embedding model cannot be loaded or run."""


class Embedder:
    """Thin wrapper over SentenceTransformer with batch progress callbacks.

    Model loading is deferred to the first encode() call so the GUI can start
    instantly, and happens on whichever background thread calls it.
    """

    def __init__(self, model_name: str, batch_size: int = 32) -> None:
        self.model_name = model_name
        self.batch_size = batch_size
        self._model = None

    def load(self) -> object:
        if self._model is not None:
            return self._model
        with _CACHE_LOCK:
            cached = _MODEL_CACHE.get(self.model_name)
            if cached is None:
                try:
                    from sentence_transformers import SentenceTransformer
                except ImportError as exc:  # pragma: no cover - dependency guard
                    raise EmbeddingError(
                        "sentence-transformers is not installed. "
                        "Run: pip install -r requirements.txt"
                    ) from exc
                try:
                    cached = SentenceTransformer(self.model_name)
                except Exception as exc:
                    raise EmbeddingError(
                        f"Could not load embedding model '{self.model_name}'.\n\n{exc}\n\n"
                        "The first run downloads the model once; after that DocDesk "
                        "works fully offline."
                    ) from exc
                _MODEL_CACHE[self.model_name] = cached
            self._model = cached
        return self._model

    @property
    def dimension(self) -> int:
        model = self.load()
        return int(model.get_sentence_embedding_dimension())

    def encode(
        self,
        texts: Sequence[str],
        progress_cb: Callable[[int, int], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> list[list[float]]:
        """Embed texts in batches, reporting progress between batches."""
        model = self.load()
        vectors: list[list[float]] = []
        total = len(texts)
        for start in range(0, total, self.batch_size):
            if should_cancel and should_cancel():
                return vectors
            batch = list(texts[start : start + self.batch_size])
            try:
                encoded = model.encode(
                    batch,
                    batch_size=self.batch_size,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                    convert_to_numpy=True,
                )
            except Exception as exc:
                raise EmbeddingError(f"Embedding failed: {exc}") from exc
            vectors.extend(vec.tolist() for vec in encoded)
            if progress_cb:
                progress_cb(min(start + len(batch), total), total)
        return vectors

    def encode_one(self, text: str) -> list[float]:
        return self.encode([text])[0]
