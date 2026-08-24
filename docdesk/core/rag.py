"""Prompt construction for retrieval-augmented answering."""
from __future__ import annotations

from docdesk.core.vectorstore import Hit

SYSTEM_PROMPT = (
    "You are DocDesk, a document assistant running entirely on the user's machine. "
    "Answer the question using ONLY the numbered context excerpts provided. "
    "Cite the excerpts you rely on inline as [1], [2], and so on. "
    "If the excerpts do not contain the answer, say plainly that the documents do "
    "not cover it — never invent facts, filenames, or page numbers. "
    "Be concise and concrete."
)

MAX_CONTEXT_CHARS = 12000


def build_context(hits: list[Hit]) -> str:
    blocks: list[str] = []
    used = 0
    for number, hit in enumerate(hits, start=1):
        block = f"[{number}] Source: {hit.citation}\n{hit.text.strip()}"
        if used + len(block) > MAX_CONTEXT_CHARS and blocks:
            break  # keep the prompt inside a size most local models handle well
        blocks.append(block)
        used += len(block)
    return "\n\n".join(blocks)


def build_messages(
    question: str,
    hits: list[Hit],
    history: list[tuple[str, str]] | None = None,
) -> list[dict[str, str]]:
    """history is a list of (user_text, assistant_text) from earlier turns."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for user_text, assistant_text in history or []:
        messages.append({"role": "user", "content": user_text})
        messages.append({"role": "assistant", "content": assistant_text})
    messages.append(
        {
            "role": "user",
            "content": (
                f"Context excerpts:\n\n{build_context(hits)}\n\n"
                f"Question: {question.strip()}"
            ),
        }
    )
    return messages


def format_sources(hits: list[Hit]) -> str:
    """One line naming each distinct source, in citation order."""
    seen: list[str] = []
    for number, hit in enumerate(hits, start=1):
        label = f"[{number}] {hit.citation}"
        if label not in seen:
            seen.append(label)
    return "  ·  ".join(seen)


NO_CONTEXT_ANSWER = (
    "I could not find anything relevant in the documents you've added. "
    "Try rephrasing the question, raising top-k in Settings, or adding more files."
)
