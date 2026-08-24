"""Application paths and user-editable settings (persisted to disk as JSON)."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from PySide6.QtCore import QStandardPaths

APP_NAME = "DocDesk"
ORG_NAME = "DocDesk"


def app_data_dir() -> Path:
    """Per-user writable directory. QApplication name must be set first."""
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    path = Path(base) if base else Path.home() / ".docdesk"
    path.mkdir(parents=True, exist_ok=True)
    return path


def vector_store_dir() -> Path:
    path = app_data_dir() / "vectorstore"
    path.mkdir(parents=True, exist_ok=True)
    return path


def manifest_path() -> Path:
    return app_data_dir() / "documents.json"


def settings_path() -> Path:
    return app_data_dir() / "settings.json"


@dataclass
class Settings:
    """Everything the user can tune from the Settings tab."""

    ollama_url: str = "http://localhost:11434"
    llm_model: str = "llama3.1"
    embed_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    top_k: int = 4
    chunk_size: int = 1000
    chunk_overlap: int = 150
    temperature: float = 0.1
    history_turns: int = 2
    request_timeout: int = 180
    last_directory: str = ""

    @classmethod
    def load(cls) -> "Settings":
        path = settings_path()
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in raw.items() if k in known})

    def save(self) -> None:
        try:
            settings_path().write_text(
                json.dumps(asdict(self), indent=2), encoding="utf-8"
            )
        except OSError:
            pass  # settings are a convenience; never take the app down over them

    def sanitized(self) -> "Settings":
        """Clamp values into ranges the pipeline can actually work with."""
        self.top_k = max(1, min(20, int(self.top_k)))
        self.chunk_size = max(200, min(4000, int(self.chunk_size)))
        self.chunk_overlap = max(0, min(self.chunk_size // 2, int(self.chunk_overlap)))
        self.temperature = max(0.0, min(2.0, float(self.temperature)))
        self.ollama_url = self.ollama_url.rstrip("/") or "http://localhost:11434"
        return self
