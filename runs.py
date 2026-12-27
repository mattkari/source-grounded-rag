"""Durable run records — every query written to disk as evidence.

The web UI keeps conversation state in `st.session_state`, which lives only as
long as a browser session: a refresh loses it. That is fine for chat, and wrong
for research. PLAN_V2 treats runs as evidence, so a question asked yesterday
must still be inspectable today.

One record per question, appended as JSON Lines, whichever shell asked it: the web
UI, `ask.py` or `main.py` (ADR 0017). `ask.py --json` prints the record it wrote.
The pipeline itself records nothing: the evaluation and the article writer go
through it too, and keep records of their own.

What is NOT stored, and why:

  * No answer text is treated as authoritative on reload. Page numbers and
    citations are re-resolved from `index/chunks.json` at render time via
    `ask.page_phrase` / `ask.footnote`, so a stale record can never put a page
    number on screen that the canonical extraction does not support (hard rule 2).
  * No credentials, and no environment dump. Only the question, the model's
    structured result, evidence chunk ids with their scores, and the validation
    outcome.
  * Chunk *text* is not duplicated. Records carry `chunk_id` and the index
    remains the single source of provenance (hard rule 7).

A record whose chunk ids no longer exist in the index — because the corpus was
re-ingested — is reported as unresolvable rather than rendered against the wrong
document. Silently matching it to a different corpus would be a provenance lie.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from config import settings

SCHEMA_VERSION = 1

# The shells a question can be asked from.
WEB, ASK, MAIN = "web", "ask.py", "main.py"

_NOT_WRITTEN = "_persist_error"      # added to a returned record only; never stored

_KEY_SHAPED = re.compile(r"\b(?:sk|pk|key)-[A-Za-z0-9_\-]{8,}")


def redact(text: str) -> str:
    """The text with anything key-shaped taken out: no credential reaches a record (hard rule 3)."""
    return _KEY_SHAPED.sub("[REDACTED]", text)


def _path() -> Path:
    return settings.runs_path


def error_text(exc: BaseException, limit: int | None = None) -> str:
    """An error as every record keeps it: its type and message on one line, redacted.
    A question that failed in the pipeline is described by what went wrong there."""
    exc = getattr(exc, "failure", exc)          # ask.QuestionFailed
    return f"{type(exc).__name__}: {redact(' '.join(str(exc).split()))[:limit]}"


def _raw_result(error: BaseException | None) -> object:
    """What the model returned in place of an answer, or {} if it returned nothing."""
    result = getattr(error, "result", None)
    return {} if result is None else result


def record(
    *,
    question: str,
    manifests: list[dict],
    shell: str,
    outcome=None,
    error: BaseException | None = None,
) -> dict:
    """Write down one question and return the record: `outcome` if it was answered or
    refused, `error` if it failed. A failure in the pipeline (`ask.QuestionFailed`)
    is recorded with the stage that failed and the passages found before it.

    `manifests` are those of the indexes that were searched, in order. More than
    one makes it a question of several sources (PLAN_V7 §6): the record then
    names each source, the instruction it was sent with and the source of every
    passage, and `document_id` names the first source only.

    Never raises into the caller's request path: failing to persist history must
    not lose the answer the user is waiting for. `write_problem` says whether it
    was written, so the shell can say so honestly.
    """
    import ask

    first = manifests[0]
    items = outcome.items if outcome else getattr(error, "items", [])
    kept = {
        "schema_version": SCHEMA_VERSION,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "asked_from": shell,
        "question": question,
        "model": getattr(outcome or error, "model", None) or settings.llm_model,
        "provider": settings.llm_provider,
        "embedding_model": first.get("embedding_model"),
        "corpus_text_sha256": first.get("corpus_text_sha256"),
        "document_id": first.get("document_id"),
        "prompt_sha256_12": outcome.prompt_hash if outcome else "",
        "evidence": [
            {"handle": i.handle, "chunk_id": i.chunk["chunk_id"], "score": float(i.score)}
            for i in items
        ],
        "result": outcome.result if outcome else _raw_result(error),
        "validation_failures": list(outcome.failures) if outcome else [],
    }
    if len(manifests) > 1:
        kept["collection"] = {
            "document_ids": [manifest["document_id"] for manifest in manifests],
            "prompt": ask.COLLECTION_PROMPT,
            "prompt_sha256_12": outcome.collection_prompt_hash if outcome else ask.collection_prompt()[1],
            "per_source_passages": settings.per_source_passages,
        }
        for entry, item in zip(kept["evidence"], items):
            entry["document_id"] = item.chunk["document_id"]
    if error is not None:
        kept["error"] = error_text(error)
        if hasattr(error, "stage"):
            kept["failed_at"] = error.stage

    try:
        path = _path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(kept, ensure_ascii=False) + "\n")
    except OSError as exc:
        kept[_NOT_WRITTEN] = f"{type(exc).__name__}: {exc}"

    return kept


def write_problem(kept: dict) -> str | None:
    """Why this record is not in the log, or None if it is."""
    return kept.get(_NOT_WRITTEN)


def as_json(kept: dict) -> str:
    """The record as the log holds it, for a reader."""
    return json.dumps({k: v for k, v in kept.items() if k != _NOT_WRITTEN}, indent=1, ensure_ascii=False)


def asked_from(kept: dict) -> str:
    """The shell that asked. Before shells were named only the web UI kept records."""
    return kept.get("asked_from", WEB)


def conversation(document_id: str | None) -> list[dict]:
    """One document's questions, oldest first; with None, every question that was
    asked of several sources, whichever they were (ADR 0017).

    A record with no document id is from before documents were named and belongs
    to the built-in thesis. A several-source question belongs to no one source.
    """
    def belongs(kept: dict) -> bool:
        if document_id is None or kept.get("collection"):
            return document_id is None and bool(kept.get("collection"))
        return kept.get("document_id", settings.document_id) == document_id

    return [kept for kept in reversed(load()) if belongs(kept)]


def load(limit: int | None = None) -> list[dict]:
    """Newest first. A corrupt line is skipped, not fatal — one bad write must
    not make the whole history unreadable."""
    path = _path()
    if not path.exists():
        return []

    records: list[dict] = []
    try:
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        return []

    records.reverse()
    return records[:limit] if limit else records


def rehydrate(record: dict, chunks: list[dict], document=None, sources: list | None = None):
    """Rebuild EvidenceItems from stored chunk ids against the CURRENT index.

    `document` is the thesis those chunks belong to (None = the built-in one),
    so a citation rendered from history names the right author and year.

    `sources` (a list of `ask.Source`) is for a record of a question asked of
    several sources: each passage is then found in its own source's index and
    carries that source's identity. `chunks` and `document` are not used.

    Returns (items, unresolved_ids). Provenance is re-read from the index rather
    than trusted from the record, so citations rendered from history are subject
    to exactly the same guarantees as a live answer.
    """
    import ask

    if sources is not None:
        by_id = {c["chunk_id"]: (c, source.document) for source in sources for c in source.chunks}
    else:
        by_id = {c["chunk_id"]: (c, document) for c in chunks}
    items, unresolved = [], []
    for entry in record.get("evidence", []):
        found = by_id.get(entry["chunk_id"])
        if found is None:
            unresolved.append(entry["chunk_id"])
            continue
        items.append(
            ask.EvidenceItem(
                handle=entry["handle"], chunk=found[0], score=entry["score"], document=found[1]
            )
        )
    return items, unresolved


def as_outcome(record: dict, chunks: list[dict], document=None, sources: list | None = None):
    """A stored record rendered through the same path as a live answer.

    Returns (QueryOutcome, unresolved_chunk_ids). Raises `ask.SchemaViolation` if what
    was recorded cannot be read as an answer. The recorded verdict is returned as it
    stands and never judged again (ADR 0020).
    """
    import ask

    ask.require_shape(record["result"])

    items, unresolved = rehydrate(record, chunks, document, sources)
    outcome = ask.QueryOutcome(
        question=record["question"],
        result=record["result"],
        items=items,
        failures=record.get("validation_failures", []),
        prompt_hash=record.get("prompt_sha256_12", ""),
        collection_prompt_hash=(record.get("collection") or {}).get("prompt_sha256_12"),
        model=record.get("model"),
    )
    return outcome, unresolved


def export_jsonl() -> str:
    """The whole history as JSONL text, for download."""
    path = _path()
    if not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def clear() -> bool:
    """Delete the history file. Returns True when it is gone afterwards."""
    path = _path()
    try:
        path.unlink(missing_ok=True)
        return True
    except OSError:
        return not path.exists()


def count() -> int:
    return len(load())
