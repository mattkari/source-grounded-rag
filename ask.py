"""Ask a question against the authorised research collection.

    python ask.py "What were the main causes of the Imar Bank scandal?"
    python ask.py --verbose-provenance "..."      # show chunk ids + verbatim passages
    python ask.py --json "..."                    # machine-readable run record

The model sees opaque evidence handles ([E1], [E2], ...) and NEVER sees a page
number. Page numbers in the output are resolved by this renderer from stored
provenance, so a page number that is not in the canonical extraction cannot
reach the output (hard rule 2 / PLAN_V2 §11.2 P2).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass

import numpy as np
from anthropic import Anthropic

import runs
from answer import (  # the answer contract (ADR 0020); other modules reach it through here
    ANSWER_SCHEMA, MARKER_RE, PAGE_CLAIM_RE, UNRESOLVED_NOTE, Reading, SchemaViolation, assign_order, is_refusal,
    malformed_handles, read, require_shape, scrub_handles, shape_problems, substitute_markers, texts, validate,
)
from config import settings
from documents import Document, default_document
from embeddings import active_model_name, embed_texts

@dataclass
class EvidenceItem:
    handle: str          # "E1"
    chunk: dict          # full provenance record
    score: float         # retrieval diagnostic — NEVER a confidence figure
    # The document the passage comes from. Identity travels with the evidence,
    # so a citation can never be given another thesis's author or year. None
    # means the built-in thesis.
    document: Document | None = None


def _document(document: Document | None) -> Document:
    """The given document, or the built-in thesis (PLAN_V4 §11)."""
    return document if document is not None else default_document(settings)


# ---------------------------------------------------------------------------
# Index
# ---------------------------------------------------------------------------


def load_index(document: Document | None = None) -> tuple[np.ndarray, list[dict], dict]:
    document = _document(document)
    vec_path = document.index_dir / "vectors.npy"
    chunk_path = document.index_dir / "chunks.json"
    manifest_path = document.index_dir / "manifest.json"
    if not vec_path.exists():
        if document.builtin:
            raise SystemExit("No index found. Run:  python ingest.py")
        raise SystemExit(f"No index found for {document.document_id}. It has not been indexed yet.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    # An index built with model A can never be queried with model B.
    if manifest["embedding_model"] != active_model_name():
        raise SystemExit(
            f"Index/model mismatch — refusing to start.\n"
            f"  index was built with : {manifest['embedding_model']}\n"
            f"  current setting is   : {active_model_name()}\n"
            f"Re-run ingest.py to rebuild the index."
        )
    return (
        np.load(vec_path),
        json.loads(chunk_path.read_text(encoding="utf-8")),
        manifest,
    )


def retrieve(
    question: str,
    vectors: np.ndarray,
    chunks: list[dict],
    k: int,
    document: Document | None = None,
) -> list[EvidenceItem]:
    query = embed_texts([question], is_query=True)[0]
    scores = vectors @ query  # both sides unit-normalised -> cosine
    order = np.argsort(-scores)[:k]
    return [
        EvidenceItem(handle=f"E{i + 1}", chunk=chunks[j], score=float(scores[j]), document=document)
        for i, j in enumerate(order)
    ]


# ---------------------------------------------------------------------------
# Several sources at once (PLAN_V7 §6)
# ---------------------------------------------------------------------------

COLLECTION_PROMPT = "collection_v1.md"


class CollectionRefused(Exception):
    """These sources cannot be searched together; the message says why."""


@dataclass
class Source:
    """One document and its index, as one member of a collection."""
    document: Document
    vectors: np.ndarray
    chunks: list[dict]
    manifest: dict


def load_sources(documents: list[Document | None]) -> list[Source]:
    """Each document's own index, loaded by the one loader. None is the built-in thesis."""
    return [Source(_document(document), *load_index(document)) for document in documents]


def retrieve_collection(question: str, sources: list[Source], k: int, per_source: int) -> list[EvidenceItem]:
    """The same cosine ranking as `retrieve`, over several indexes.

    The question is embedded once. Each source is ranked by itself and gives at
    most `per_source` passages; those are merged by score and the best `k` kept.
    The cap is what stops one long document taking every place. Scores from
    different documents are compared as they stand: that is an assumption, and
    a score remains a diagnostic, never a confidence (hard rule 4).
    """
    if not sources:
        raise CollectionRefused("No source was chosen.")
    models = sorted({str(source.manifest.get("embedding_model")) for source in sources})
    if len(models) != 1:
        raise CollectionRefused(
            "These sources were indexed with different embedding models "
            f"({', '.join(models)}), so their passages cannot be ranked together."
        )
    seen = [source.document.document_id for source in sources]
    if len(set(seen)) != len(seen):
        raise CollectionRefused("The same source was chosen twice.")
    query = embed_texts([question], is_query=True)[0]
    picked = []
    for place, source in enumerate(sources):
        scores = source.vectors @ query
        for index in np.argsort(-scores)[:per_source]:
            picked.append((-float(scores[index]), place, int(index)))
    picked.sort()
    return [
        EvidenceItem(handle=f"E{n + 1}", chunk=sources[place].chunks[index], score=-negative,
                     document=sources[place].document)
        for n, (negative, place, index) in enumerate(picked[:k])
    ]


def collection_prompt() -> tuple[str, str]:
    """The instruction a question over several sources is sent with, and its hash."""
    text = (settings.prompt_path.parent / COLLECTION_PROMPT).read_text(encoding="utf-8")
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------------------
# Model-facing evidence (no page numbers, by construction)
# ---------------------------------------------------------------------------


def is_apparatus(chunk: dict) -> bool:
    """Older indexes predate the tag; absent means an ordinary source passage."""
    return chunk.get("kind") == "apparatus"


def render_evidence_block(items: list[EvidenceItem]) -> str:
    lines = []
    for item in items:
        c = item.chunk
        header = f"[{item.handle}] {_document(item.document).short_title}"
        if c["chapter"]:
            header += f" — Chapter: {c['chapter']}"
        if c["section"]:
            header += f" — Section: {c['section']}"
        if is_apparatus(c):
            # The model must not read a cited title as a claim the author made.
            header += (
                " — REFERENCE APPARATUS: a list of works cited, not the author's"
                " argument. Supports only what the thesis cites, never what it claims."
            )
        lines.append(f"{header}\n\"{c['text']}\"")
    return "\n\n".join(lines)


_client: Anthropic | None = None
_prompt_cache: tuple[str, str] | None = None


def _get_client() -> Anthropic:
    """One client for the process — main.py's loop must not rebuild it per question."""
    global _client
    if _client is None:
        _client = Anthropic(api_key=settings.anthropic_api_key)
    return _client


def _get_prompt() -> tuple[str, str]:
    global _prompt_cache
    if _prompt_cache is None:
        text = settings.prompt_path.read_text(encoding="utf-8")
        _prompt_cache = (text, hashlib.sha256(text.encode("utf-8")).hexdigest()[:12])
    return _prompt_cache


INSTRUCTIONS_HEADING = "INSTRUCTIONS FOR THIS ANSWER\n============================"


def call_model(
    question: str, items: list[EvidenceItem], instructions: str | None = None, model: str | None = None
) -> tuple[dict, str]:
    """`instructions` is a versioned, hashed prompt file's text, appended to the
    request by the article writer only (PLAN_V6, ADR 0005). It adds rules of
    form; the system prompt, the evidence block and the schema are unchanged.
    With None — every question, every evaluation run — the request is exactly
    what it was before the parameter existed.

    `model` is the one chosen in the Ask view (ADR 0019); None is the configured
    one. It changes which model is asked and nothing else in the request."""
    model = model or settings.llm_model
    system_prompt, prompt_hash = _get_prompt()
    user_content = (
        f"EVIDENCE\n========\n{render_evidence_block(items)}\n\n"
        f"QUESTION\n========\n{question}"
    )
    if instructions is not None:
        user_content += f"\n\n{INSTRUCTIONS_HEADING}\n{instructions}"

    if settings.llm_provider == "ollama":
        return _call_ollama(system_prompt, user_content, model), prompt_hash

    client = _get_client()
    response = client.messages.create(
        model=model,
        max_tokens=settings.llm_max_tokens,
        system=[{"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}],
        output_config={"format": {"type": "json_schema", "schema": ANSWER_SCHEMA}},
        messages=[{"role": "user", "content": user_content}],
    )

    if response.stop_reason == "refusal":
        raise SystemExit(f"Model declined the request: {response.stop_details}")

    text = next((b.text for b in response.content if b.type == "text"), None)
    if text is None:
        raise SystemExit(f"No text block in response (stop_reason={response.stop_reason})")
    return json.loads(text), prompt_hash


class ExplorerUnavailable(Exception):
    """The configured provider cannot run the exploring agent."""


def call_explorer(system_prompt: str, messages: list[dict], tools: list[dict]) -> dict:
    """One turn of the exploring agent (PLAN_V7 §14, ADR 0014).

    This is the second place the generation model is called, and the only one
    that offers it tools. It makes exactly one request and returns what came
    back; the loop, the budget and the tools themselves are plain code in
    `article/explorer.py`. Nothing here is used by a question, by a drafted
    section or by the evaluation. Tests replace this function, as they replace
    `call_model`, and never make a live call.

    Returns {"stop_reason", "content", "tool_calls", "usage"}. `content` is the
    reply exactly as the provider gave it, to be sent back unchanged on the
    next turn; `tool_calls` is the same reply's tool requests as plain dicts.
    """
    if settings.llm_provider != "anthropic":
        raise ExplorerUnavailable(
            f"Exploring needs a provider with tool use; LLM_PROVIDER is {settings.llm_provider}. "
            "Write the outline yourself, or use the coverage of the retrieval preview."
        )
    client = _get_client()
    response = client.messages.create(
        model=settings.llm_model,
        max_tokens=settings.explorer_step_max_tokens,
        system=[{"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}],
        cache_control={"type": "ephemeral"},      # the conversation only grows, so its prefix is reused
        tools=tools,
        messages=messages,
    )
    usage = response.usage
    return {
        "stop_reason": response.stop_reason,
        "content": response.content,
        "tool_calls": [{"id": block.id, "name": block.name, "input": block.input}
                       for block in response.content if block.type == "tool_use"],
        "usage": {
            "input_tokens": usage.input_tokens + (getattr(usage, "cache_read_input_tokens", 0) or 0)
            + (getattr(usage, "cache_creation_input_tokens", 0) or 0),
            "output_tokens": usage.output_tokens,
        },
    }


def _call_ollama(system_prompt: str, user_content: str, model: str) -> dict:
    """Generation against a local Ollama server — a fallback, not the default.

    Why this exists: it removes the API dependency entirely, so the pipeline can
    be demonstrated with no credentials and no spend.

    Why it is NOT the default: measured on a Raspberry Pi 5, the only model that
    fits in available RAM produces ~8 tokens/second, so a ~700-token answer takes
    roughly 90 seconds. More importantly, the grounding contract — emit opaque
    [En] handles, never a page number, answer `insufficient` rather than guess —
    depends on strict instruction-following that a small model does not reliably
    deliver. A wrong handle or an invented page number is a worse failure here
    than a slow answer, and validation will record it as one (hard rule 9).

    Ollama enforces the JSON schema itself via `format`, so a malformed payload
    surfaces as a recorded failure rather than a silent retry.
    """
    import urllib.error
    import urllib.request

    payload = json.dumps(
        {
            "model": model,
            "stream": False,
            "format": ANSWER_SCHEMA,
            "options": {"temperature": 0, "num_predict": settings.ollama_num_predict},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
        }
    ).encode("utf-8")

    request = urllib.request.Request(
        f"{settings.ollama_host.rstrip('/')}/api/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
    )

    try:
        with urllib.request.urlopen(request, timeout=settings.ollama_timeout) as response:
            body = json.loads(response.read())
    except urllib.error.URLError as exc:
        raise SystemExit(
            f"Local model at {settings.ollama_host} is unreachable: {exc}. "
            "Start it with `ollama serve`, or set LLM_PROVIDER=anthropic."
        ) from exc
    except TimeoutError as exc:
        raise SystemExit(
            f"Local model did not answer within {settings.ollama_timeout}s. "
            "Small models on a Pi are slow; raise OLLAMA_TIMEOUT or use a hosted provider."
        ) from exc

    content = (body.get("message") or {}).get("content")
    if not content:
        raise SystemExit(f"Local model returned no content: {body!r}")

    try:
        return json.loads(content)
    except json.JSONDecodeError as exc:
        # Not retried: malformed output is a recorded result, never hidden.
        raise SystemExit(
            f"Local model returned output that is not valid JSON ({exc}). "
            "This is a recorded failure, not a transient error."
        ) from exc


# ---------------------------------------------------------------------------
# Reader-facing rendering — the ONLY place page numbers are produced
# ---------------------------------------------------------------------------


def _pdf_pages(pages: list[int]) -> str:
    """"PDF p. 67", "PDF pp. 66–67" for a run, "PDF pp. 28, 31" otherwise."""
    if len(pages) == 1:
        return f"PDF p. {pages[0]}"
    if pages == list(range(pages[0], pages[-1] + 1)):
        return f"PDF pp. {pages[0]}–{pages[-1]}"
    return "PDF pp. " + ", ".join(str(page) for page in pages)


def page_phrase(chunk: dict) -> str:
    """The page reference a reader is shown. Everything in it is stored provenance.

    A printed label appears only if it was stored for the first or last page of
    the passage. A page with no printed number is never given one: it is named
    by its PDF page, taken from the passage's own record of which of its pages
    carry no number, and marked for verification (hard rules 2 and 6).
    """
    start, end = chunk["page_start"], chunk["page_end"]
    if start is not None and end is not None:
        return f"p. {start}" if start == end else f"pp. {start}–{end}"

    recorded = chunk.get("pages_unresolved")
    span = list(range(chunk["pdf_page_start"], chunk["pdf_page_end"] + 1))
    label = start if start is not None else end

    if label is None:
        # No printed number at either end. An older index did not record which
        # pages lack one; the stored PDF range is then all that can be named.
        return f"page not printed on source page ({_pdf_pages(recorded or span)}) [VERIFY]"
    if recorded:
        verb = "has" if len(recorded) == 1 else "have"
        return f"p. {label} and {_pdf_pages(recorded)}, which {verb} no printed number [VERIFY]"
    return f"p. {label} and {_pdf_pages(span)}, at least one of which has no printed number [VERIFY]"


def footnote(index: int, item: EvidenceItem) -> str:
    c = item.chunk
    source = _document(item.document)
    parts = [f"{source.author} ({source.year})"]
    if c["chapter"]:
        # An article prints sections, not chapters: its top-level heading is named as one.
        parts.append(f"§ {c['chapter']}" if source.kind == "article" else f"Ch. “{c['chapter']}”")
    if c["section"]:
        parts.append(f"§ {c['section']}")
    parts.append(page_phrase(c))
    suffix = f" [reference list — what the {source.kind} cites, not what it argues]" if is_apparatus(c) else ""
    return f"{index}. " + ", ".join(parts) + "." + suffix


def refusal_notice(items: list[EvidenceItem]) -> str:
    """Composed from retrieval metadata by code — not written by the model."""
    seen: list[str] = []
    for item in items:
        label = item.chunk["section"] or item.chunk["chapter"] or "untitled section"
        label = label if len(label) < 70 else label[:67] + "..."
        if label not in seen:
            seen.append(label)
    searched = "; ".join(seen[:4])
    return (
        "REFUSAL — the authorised research collection does not contain sufficient "
        "evidence to answer this question.\n\n"
        f"Retrieval searched the whole collection and returned passages from: {searched}. "
        "None of them address the question as asked.\n\n"
        "This is a statement about the collection, not about the topic."
    )


def render(question: str, result: dict, items: list[EvidenceItem], verbose: bool) -> str:
    out: list[str] = []
    rule = "─" * 74
    out.append(rule)
    out.append(f"QUESTION: {question}")
    out.append(rule)

    reading = read(result, items)
    out.append(f"\nEvidence sufficiency: {reading.sufficiency.upper()}\n")
    out.append(refusal_notice(items) if reading.refused else reading.answer)

    if reading.limits:
        out.append("\nLIMITS OF THIS ANSWER")
        out += [f"  • {line}" for line in reading.limits]

    if reading.gaps:
        out.append("\nNOT COVERED BY THE COLLECTION")
        out += [f"  • {line}" for line in reading.gaps]

    if reading.interpretation:
        out.append("\n[AI INTERPRETATION] — inference beyond what the source states;")
        out.append("not the author's published position.")
        out += [f"  • {line}" for line in reading.interpretation]

    if reading.notes:
        out.append("\n" + "─" * 30)
        for n, item in reading.notes:
            out.append(footnote(n, item))
            if verbose:
                out.append(f"     chunk_id: {item.chunk['chunk_id']}")
                out.append(f"     retrieval score (diagnostic, not confidence): {item.score:.4f}")
                out.append(f"     verbatim: “{item.chunk['text'][:400]}…”")

    out.append("\nRETRIEVAL DIAGNOSTICS (not a confidence measure)")
    several = len({_document(item.document).document_id for item in items}) > 1
    for item in items:
        c = item.chunk
        label = (c["section"] or c["chapter"] or "—")[:52]
        if several:                         # say which source each passage is from
            who = _document(item.document)
            label = f"{who.author} ({who.year}) — {label}"
        out.append(f"  {item.handle}  score={item.score:.4f}  {page_phrase(c):<14} {label}")

    return "\n".join(out)


# ---------------------------------------------------------------------------
# The one pipeline. ask.py (single question) and main.py (interactive loop)
# are both thin shells over run_query — retrieval, generation, validation and
# citation resolution exist in exactly one place.
# ---------------------------------------------------------------------------


@dataclass
class QueryOutcome:
    question: str
    result: dict
    items: list[EvidenceItem]
    failures: list[str]
    prompt_hash: str
    # False only for the evaluation baseline (PLAN_V5): the same prompt and the
    # same model, asked with an empty evidence block.
    evidence_retrieved: bool = True
    # Set only when the question was asked of several sources at once (PLAN_V7 §6):
    # the hash of the collection instruction it was sent with.
    collection_prompt_hash: str | None = None
    # The model that was asked. On an answer reopened from the run log it may not be
    # the one configured now.
    model: str | None = None

    @property
    def grounded(self) -> bool:
        # With nothing retrieved there is nothing to be grounded in.
        return self.evidence_retrieved and not self.failures

    def reading(self) -> Reading:
        return read(self.result, self.items)

    def rendered(self, verbose: bool = False) -> str:
        if not self.evidence_retrieved:
            raise RuntimeError(
                "A no-retrieval baseline answer is an evaluation record. "
                "It is never rendered as an answer."
            )
        return render(self.question, self.result, self.items, verbose)


# Where a question can fail.
RETRIEVAL, GENERATION, VALIDATION = "retrieval", "generation", "validation"


class QuestionFailed(Exception):
    """A question the pipeline could not finish (ADR 0018).

    It keeps what had been found by then: the `stage` that failed, the passages
    already retrieved (`items`, empty if retrieval is what failed) and the
    `failure` itself. It is raised, not returned, so that a failed question can
    never be handled as an answer. Nothing is asked again (hard rule 9).
    """

    def __init__(self, stage: str, items: list[EvidenceItem], failure: BaseException,
                 model: str | None = None) -> None:
        super().__init__(f"{stage} failed: {type(failure).__name__}: {failure}")
        self.stage, self.items, self.failure, self.model = stage, items, failure, model
        # What the model returned, when it returned something that is not an answer.
        self.result = getattr(failure, "result", None)


def run_query(
    question: str,
    vectors: np.ndarray,
    chunks: list[dict],
    top_k: int | None = None,
    document: Document | None = None,
    *,
    retrieve_evidence: bool = True,
    instructions: str | None = None,
    collection: list[Source] | None = None,
    model: str | None = None,
) -> QueryOutcome:
    """Retrieve -> ground -> validate. No printing, no process control.

    Anything that goes wrong on the way is raised as `QuestionFailed`, which
    carries the passages already retrieved.

    `document` is the thesis the index belongs to; None is the built-in one.
    It is attached to every evidence item, which is where citations read it.

    `retrieve_evidence=False` is the evaluation baseline (PLAN_V2 §20, PLAN_V5):
    retrieval is skipped and the same `call_model` and the same `validate` run
    on an empty evidence list, so the two conditions differ in exactly one
    variable. It is not a second pipeline, and no shell exposes it — only
    evaluate.py passes it.

    `instructions` is passed on to `call_model` by the article writer only. It
    plays no part in retrieval: the passages are found from the question alone.

    `collection` asks the question of several sources at once (PLAN_V7 §6). The
    passages then come from `retrieve_collection`, `vectors`, `chunks` and
    `document` are not used, and the collection instruction is sent with the
    question, ahead of any other instructions. It is the same model call and
    the same validation. With None, which is every question of one document and
    every evaluation run, nothing here is different from before the parameter
    existed.

    `model` is the generation model chosen for this question in the Ask view
    (ADR 0019). Only app.py passes it. None is the configured model.
    """
    asked = model or settings.llm_model
    if collection is not None and not retrieve_evidence:
        raise CollectionRefused("The no-retrieval baseline is an evaluation of one document only.")
    collection_hash = None
    items: list[EvidenceItem] = []
    stage = RETRIEVAL
    try:
        if collection is not None:
            items = retrieve_collection(question, collection, top_k or settings.top_k, settings.per_source_passages)
            rules, collection_hash = collection_prompt()
            instructions = rules if instructions is None else f"{rules}\n\n{instructions}"
        elif retrieve_evidence:
            items = retrieve(question, vectors, chunks, top_k or settings.top_k, document)
        stage = GENERATION
        result, prompt_hash = _generate(question, items, instructions, model)
        stage = VALIDATION
        require_shape(result)
        failures = validate(result, items)
    except CollectionRefused:
        raise                                   # never asked, so there is no failure to describe
    except (Exception, SystemExit) as exc:      # described, never retried (hard rule 9)
        raise QuestionFailed(stage, items, exc, asked) from exc
    return QueryOutcome(
        question=question,
        result=result,
        items=items,
        failures=failures,
        prompt_hash=prompt_hash,
        evidence_retrieved=retrieve_evidence,
        collection_prompt_hash=collection_hash,
        model=asked,
    )


def _generate(question: str, items: list[EvidenceItem], instructions: str | None,
              model: str | None = None) -> tuple[dict, str]:
    """The one call to the model. An argument is passed only when there is one,
    so a question is sent exactly as it always was."""
    extra = {name: value for name, value in (("instructions", instructions), ("model", model)) if value is not None}
    return call_model(question, items, **extra)


def draft_from_evidence(
    question: str, items: list[EvidenceItem], instructions: str | None = None
) -> QueryOutcome:
    """The same model call and the same validation, on passages already chosen.

    Used only by the article writer (PLAN_V6 §6) to draft an introduction,
    transition or conclusion from the passages an article's sections already
    cite. Nothing new is retrieved, so the text cannot draw on a passage the
    sections did not use; a handle outside `items` fails validation as always.
    It is not a second pipeline, and no shell exposes it.
    """
    result, prompt_hash = _generate(question, items, instructions)
    require_shape(result)
    return QueryOutcome(
        question=question,
        result=result,
        items=items,
        failures=validate(result, items),
        prompt_hash=prompt_hash,
    )


def suggest_from_text(task: str, instructions: str) -> tuple[dict, str]:
    """The same model call with no evidence at all.

    Used only by the article writer, to suggest an introduction or a conclusion
    from the article's own section text (ADR 0008). Nothing is retrieved and
    nothing is cited, so the result is never an answer and is never validated or
    rendered as one: the caller checks it and shows it to the researcher as a
    suggestion to edit. No shell exposes it.
    """
    result, prompt_hash = _generate(task, [], instructions)
    require_shape(result)
    return result, prompt_hash


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Query the authorised research collection.")
    parser.add_argument("question", help="the question to ask")
    parser.add_argument("-k", "--top-k", type=int, default=settings.top_k)
    parser.add_argument("--verbose-provenance", action="store_true",
                        help="print chunk ids and verbatim passages under each footnote")
    parser.add_argument("--json", action="store_true", help="print the run record that was logged")
    parser.add_argument("--document", action="append", default=None, metavar="ID",
                        help="id of an uploaded document (default: the built-in thesis). Give it more than "
                             "once to ask several sources at once; the built-in thesis's own id may be one of them")
    args = parser.parse_args(argv)

    documents = []
    if args.document:
        import upload  # only needed for an uploaded document; pulls in the PDF tools

        try:
            documents = [upload.find_document(document_id) for document_id in args.document]
        except upload.UploadRefused as exc:
            raise SystemExit(str(exc))

    sources = load_sources(documents) if len(documents) > 1 else None
    if sources is None:
        document = documents[0] if documents else None
        vectors, chunks, manifest = load_index(document)
    manifests = [source.manifest for source in sources] if sources else [manifest]

    outcome = error = None
    try:
        outcome = (run_query(args.question, None, None, args.top_k, collection=sources) if sources
                   else run_query(args.question, vectors, chunks, args.top_k, document))
    except (Exception, SystemExit) as exc:      # recorded, never retried (hard rule 9)
        error = exc

    # Whatever happened is evidence, so it is written down before it is shown (ADR 0017).
    record = runs.record(question=args.question, manifests=manifests, shell=runs.ASK, outcome=outcome, error=error)
    if runs.write_problem(record):
        print(f"!! this question could not be saved to the run log: {runs.write_problem(record)}", file=sys.stderr)
    if args.json:
        print(runs.as_json(record))
    if error is not None:
        print(f"!! query failed: {record['error']}", file=sys.stderr)
        return 1
    failures = outcome.failures
    if args.json:
        return 1 if failures else 0

    print(outcome.rendered(args.verbose_provenance))

    # A validation failure is a recorded research result, not a silent retry.
    if failures:
        print("\n" + "!" * 74)
        print("VALIDATION FAILED — this answer is not certified grounded:")
        for f in failures:
            print(f"  ✗ {f}")
        print("!" * 74)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
