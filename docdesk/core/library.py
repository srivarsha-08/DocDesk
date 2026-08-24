"""On-disk record of which documents have been ingested.

Chroma holds the vectors; this manifest holds the human-facing document list so
the UI can render it without scanning the whole index.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path


@dataclass
class DocumentRecord:
    doc_id: str
    name: str
    path: str
    pages: int
    chunks: int
    size_bytes: int
    added_at: str
    embed_model: str
    chunk_size: int

    @property
    def exists_on_disk(self) -> bool:
        return Path(self.path).is_file()

    def summary(self) -> str:
        pages = f"{self.pages} page{'s' if self.pages != 1 else ''}"
        chunks = f"{self.chunks} chunk{'s' if self.chunks != 1 else ''}"
        return f"{pages} · {chunks} · added {self.added_at[:10]}"


def make_doc_id(path: str | Path, embed_model: str) -> str:
    key = f"{Path(path).resolve().as_posix()}::{embed_model}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


class Library:
    """A tiny JSON-backed store; saved after every mutation."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._records: dict[str, DocumentRecord] = {}
        self.load()

    def load(self) -> None:
        self._records = {}
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        known = {f.name for f in fields(DocumentRecord)}
        for entry in raw.get("documents", []):
            try:
                record = DocumentRecord(**{k: v for k, v in entry.items() if k in known})
            except TypeError:
                continue  # skip records written by an older/newer schema
            self._records[record.doc_id] = record

    def save(self) -> None:
        payload = {"version": 1, "documents": [asdict(r) for r in self._records.values()]}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError:
            pass

    def add(self, record: DocumentRecord) -> None:
        self._records[record.doc_id] = record
        self.save()

    def remove(self, doc_id: str) -> None:
        if self._records.pop(doc_id, None) is not None:
            self.save()

    def get(self, doc_id: str) -> DocumentRecord | None:
        return self._records.get(doc_id)

    def has_path(self, path: str | Path, embed_model: str) -> bool:
        return make_doc_id(path, embed_model) in self._records

    def for_model(self, embed_model: str) -> list[DocumentRecord]:
        records = [r for r in self._records.values() if r.embed_model == embed_model]
        return sorted(records, key=lambda r: r.name.lower())

    def all(self) -> list[DocumentRecord]:
        return list(self._records.values())
