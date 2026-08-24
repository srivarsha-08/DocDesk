"""Split loaded pages into overlapping chunks that keep their page number."""
from __future__ import annotations

import re
from dataclasses import dataclass

from docdesk.core.loaders import Page

_PARAGRAPH_SPLIT = re.compile(r"\n\s*\n")
_WHITESPACE = re.compile(r"[ \t]+")


@dataclass
class Chunk:
    text: str
    page: int | None
    index: int  # position within the document, 0-based


def normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _WHITESPACE.sub(" ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def chunk_pages(pages: list[Page], chunk_size: int, overlap: int) -> list[Chunk]:
    """Chunk page by page so every chunk can cite exactly one page."""
    overlap = max(0, min(overlap, chunk_size // 2))
    chunks: list[Chunk] = []
    for page in pages:
        text = normalize(page.text)
        if not text:
            continue
        for piece in _split_text(text, chunk_size, overlap):
            chunks.append(Chunk(text=piece, page=page.number, index=len(chunks)))
    return chunks


def _split_text(text: str, chunk_size: int, overlap: int) -> list[str]:
    if len(text) <= chunk_size:
        return [text]

    # Pack whole paragraphs where possible, only hard-splitting oversized ones.
    units: list[str] = []
    for paragraph in _PARAGRAPH_SPLIT.split(text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= chunk_size:
            units.append(paragraph)
        else:
            units.extend(_split_sentences(paragraph, chunk_size))

    pieces: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current}\n\n{unit}" if current else unit
        if len(candidate) <= chunk_size:
            current = candidate
            continue
        if current:
            pieces.append(current)
            # Carry a tail of the previous chunk forward for context, but only
            # while the result still fits inside chunk_size.
            tail = current[-overlap:].lstrip() if overlap else ""
            joined = f"{tail}\n\n{unit}"
            current = joined if tail and len(joined) <= chunk_size else unit
        else:
            current = unit
    if current:
        pieces.append(current)
    return [p for p in pieces if p.strip()]


def _split_sentences(paragraph: str, chunk_size: int) -> list[str]:
    """Break an over-long paragraph on sentence ends, then on hard length."""
    sentences = re.split(r"(?<=[.!?])\s+", paragraph)
    out: list[str] = []
    current = ""
    for sentence in sentences:
        if len(sentence) > chunk_size:
            if current:
                out.append(current)
                current = ""
            out.extend(
                sentence[i : i + chunk_size] for i in range(0, len(sentence), chunk_size)
            )
            continue
        candidate = f"{current} {sentence}".strip()
        if len(candidate) <= chunk_size:
            current = candidate
        else:
            out.append(current)
            current = sentence
    if current:
        out.append(current)
    return out
