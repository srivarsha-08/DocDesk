"""Turn a file on disk into a list of (page_number, text) pages."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PDF_SUFFIXES = {".pdf"}
TEXT_SUFFIXES = {
    ".txt", ".md", ".markdown", ".rst", ".text", ".log",
    ".csv", ".json", ".yaml", ".yml", ".py", ".js", ".ts", ".html",
}
SUPPORTED_SUFFIXES = PDF_SUFFIXES | TEXT_SUFFIXES

FILE_DIALOG_FILTER = (
    "Documents (*.pdf *.txt *.md *.markdown *.rst *.text *.log *.csv "
    "*.json *.yaml *.yml *.py *.js *.ts *.html);;PDF files (*.pdf);;"
    "Text files (*.txt *.md);;All files (*)"
)

MAX_BYTES = 200 * 1024 * 1024


class DocumentLoadError(Exception):
    """Raised when a file cannot be read or contains no extractable text."""


@dataclass
class Page:
    number: int | None  # 1-based page number for PDFs, None for plain text
    text: str


def is_supported(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_SUFFIXES


def load_document(path: str | Path) -> list[Page]:
    p = Path(path)
    if not p.is_file():
        raise DocumentLoadError(f"Not a file: {p}")
    try:
        size = p.stat().st_size
    except OSError as exc:
        raise DocumentLoadError(f"Could not read {p.name}: {exc}") from exc
    if size == 0:
        raise DocumentLoadError(f"{p.name} is empty.")
    if size > MAX_BYTES:
        raise DocumentLoadError(f"{p.name} is larger than 200 MB and was skipped.")

    suffix = p.suffix.lower()
    if suffix in PDF_SUFFIXES:
        pages = _load_pdf(p)
    elif suffix in TEXT_SUFFIXES:
        pages = _load_text(p)
    else:
        raise DocumentLoadError(f"Unsupported file type: {suffix or p.name}")

    pages = [pg for pg in pages if pg.text.strip()]
    if not pages:
        raise DocumentLoadError(
            f"No extractable text in {p.name}. Scanned PDFs need OCR first."
        )
    return pages


def _load_pdf(path: Path) -> list[Page]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise DocumentLoadError(
            "pypdf is not installed; PDF support is unavailable."
        ) from exc

    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            # Many PDFs are "encrypted" with an empty owner password.
            if reader.decrypt("") == 0:
                raise DocumentLoadError(f"{path.name} is password-protected.")
        pages = []
        for index, page in enumerate(reader.pages, start=1):
            try:
                text = page.extract_text() or ""
            except Exception:
                text = ""  # one bad page should not sink the whole document
            pages.append(Page(number=index, text=text))
        return pages
    except DocumentLoadError:
        raise
    except Exception as exc:
        raise DocumentLoadError(f"Could not parse {path.name}: {exc}") from exc


def _load_text(path: Path) -> list[Page]:
    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            return [Page(number=None, text=path.read_text(encoding=encoding))]
        except UnicodeDecodeError:
            continue
        except OSError as exc:
            raise DocumentLoadError(f"Could not read {path.name}: {exc}") from exc
    raise DocumentLoadError(f"Could not decode {path.name} as text.")
