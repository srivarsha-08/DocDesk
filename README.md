# DocDesk

A native desktop assistant for asking questions about your own documents. No browser,
no web server, no cloud: PDFs and text files are chunked, embedded and indexed on your
machine, and answered by a local Ollama model.

```
┌── Documents ─┬────────────── Chat ──────────────┐
│ Add Files…   │  You: What does the SLA promise? │
│ Add Folder…  │                                   │
│ ▸ report.pdf │  DocDesk: 99.9% uptime … [1]      │
│   12 pages   │  Sources — [1] report.pdf, p. 4   │
│ ▸ notes.txt  │                                   │
│ [Settings]   │  [ Ask a question…       ] [Ask]  │
└──────────────┴───────────────────────────────────┘
 Ollama connected (3 models)   Embedding report.pdf — 40/120 chunks  [████░░] [Cancel]
```

## What it does

- **Add PDFs or text files** individually or a whole folder (recursive).
- **Ingestion runs on a background QThread** — the window stays responsive, shows
  per-file progress, and can be cancelled mid-run.
- **Ask questions** and get an answer streamed token by token, with the source
  filenames and page numbers the answer came from.
- **Everything persists.** The vector index and document list are written to disk,
  so your library survives restarts.
- **Everything is local.** The only network call DocDesk makes is to your own Ollama
  server; the embedding model is downloaded once and then runs offline.

## Requirements

- Python 3.10+
- [Ollama](https://ollama.com) running locally with at least one model pulled

```bash
pip install -r requirements.txt
ollama serve          # in another terminal, if it is not already running
ollama pull llama3.1  # or any model you prefer
```

The first ingestion downloads the embedding model
(`sentence-transformers/all-MiniLM-L6-v2`, ~90 MB). After that DocDesk works with the
network off.

## Run it

```bash
python run.py          # or: python -m docdesk
python selftest.py     # headless check of deps, embeddings, index and Ollama
```

## Using it

1. **Documents tab → Add Files…** Pick PDFs (`.pdf`) or text files (`.txt`, `.md`,
   `.csv`, `.json`, source files…). The status bar shows load → chunk → embed → index
   progress; **Cancel** stops after the current file.
2. **Type a question** in the box at the bottom. Enter sends it, Shift+Enter adds a
   newline. **Stop** aborts a running answer.
3. **Sources** appear under each answer as `[1] report.pdf, p. 4`, matching the `[1]`
   citations the model uses inline.
4. **Remove Selected** deletes a document's vectors from the index. The file on disk is
   never touched.

## Settings tab

| Setting | Meaning |
| --- | --- |
| Model | Ollama model used for answering; **Refresh** re-reads the installed list |
| Server URL | Where Ollama listens (default `http://localhost:11434`) |
| Temperature | Lower = more literal and grounded in the excerpts |
| Top-k chunks | How many retrieved chunks are fed to the model as context |
| Chunk size / overlap | Characters per chunk; applies to newly added documents |
| Chat memory | How many earlier turns are sent along, for follow-up questions |
| Embedding model | Any sentence-transformers model name |

Changes save immediately. Each embedding model gets its **own** index, so switching
models hides (never corrupts) documents ingested with the previous one — re-add them
to index them under the new model.

## Where your data lives

Everything is under the per-user app data folder — **File → Open Data Folder**:

| Path | Contents |
| --- | --- |
| `vectorstore/` | ChromaDB index (chunk text, embeddings, metadata) |
| `documents.json` | The document list shown in the sidebar |
| `settings.json` | Your settings |

Deleting that folder resets DocDesk completely.

## How it works

```
Add file ──► load (pypdf / text)  ──► chunk (page-aware, overlapping)
                                        │
                                        ▼
                        sentence-transformers embeddings
                                        │
                                        ▼
                             ChromaDB (cosine, on disk)

Ask ──► embed question ──► top-k chunks ──► prompt with numbered excerpts
                                                    │
                                                    ▼
                                    Ollama /api/chat (streamed) ──► answer + sources
```

Chunks are built **page by page**, so every chunk carries the exact page it came from
and citations stay honest. The prompt instructs the model to answer only from the
supplied excerpts and to say so when they don't cover the question.

## Project layout

| Path | Role |
| --- | --- |
| `docdesk/app.py` | `QApplication` setup and entry point |
| `docdesk/config.py` | Paths and the persisted `Settings` dataclass |
| `docdesk/core/loaders.py` | PDF/text → pages, with readable error messages |
| `docdesk/core/chunking.py` | Page-aware, size-bounded overlapping chunker |
| `docdesk/core/embeddings.py` | Lazy, cached sentence-transformers wrapper |
| `docdesk/core/vectorstore.py` | Persistent ChromaDB collection (locked, per-model) |
| `docdesk/core/library.py` | JSON manifest of ingested documents |
| `docdesk/core/llm.py` | Streaming Ollama client |
| `docdesk/core/rag.py` | Prompt and citation formatting |
| `docdesk/workers/ingest.py` | Ingestion worker (QThread) |
| `docdesk/workers/answer.py` | Retrieval + streaming answer worker, Ollama probe |
| `docdesk/ui/` | Main window, chat view, document panel, settings, stylesheet |

## Threading model

The GUI thread never does I/O or model work. Each long task lives on its own
`QThread` and talks back only through signals:

| Worker | Emits |
| --- | --- |
| `IngestWorker` | `progress`, `document_ready`, `document_failed`, `fatal`, `finished` |
| `AnswerWorker` | `status`, `sources`, `fragment`, `failed`, `finished` |
| `OllamaProbeWorker` | `result(available, models, error)` |

Both workers expose `cancel()` (a `threading.Event`), checked between files, embedding
batches and streamed tokens. `closeEvent` cancels and joins them so the app exits
cleanly. The single `VectorStore` instance is shared and guarded by a lock, so you can
ask questions while a batch is still being indexed.

## Errors you might see

| Situation | What happens |
| --- | --- |
| Ollama not running | Status bar shows "Ollama not reachable"; asking shows a dialog with the `ollama serve` / `ollama pull` steps |
| Model not pulled | Dialog lists the models you *do* have, plus the `ollama pull` command |
| Scanned/image-only PDF | File is skipped with "No extractable text … needs OCR first"; the rest of the batch continues |
| Password-protected or corrupt file | Skipped with the reason, listed in a summary dialog at the end |
| No relevant chunks | The assistant says so instead of inventing an answer |

Nothing in that list crashes the app — failures are reported per file and the batch
carries on.
