"""Single validated settings object, read once at startup.

DEMO SCOPE: provider/model choice is hard-coded here deliberately. The full
provider abstraction (EmbeddingProvider / GenerationProvider interfaces,
EMBEDDING_PROVIDER / LLM_PROVIDER env switching) comes later — see
docs/plans/PLAN_V2.md §21. This module is the ONLY place a vendor model
string may appear (CLAUDE.md hard rule 1).

Credentials come from the environment only (hard rule 3).

This module also carries the DOCUMENT PROFILE and the LAYOUT PROFILE. The
layout profile holds the constants that are true of one particular PDF —
type sizes, header/footer band positions, which printed feature carries the
chapter. They live here rather than in ingest.py so that swapping the corpus
is a settings change plus a measurement run, not a code edit. Every value
below was measured from the PDF named in `pdf_path`; none is a guess. When
you change the document, re-measure them.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Settings:
    # --- paths -------------------------------------------------------------
    pdf_path: Path = ROOT / "data" / "karimov-2017-quranic-justice.pdf"
    index_dir: Path = ROOT / "index"
    canonical_dir: Path = ROOT / "data" / "canonical"
    prompt_path: Path = ROOT / "prompts" / "system_grounded_v3.md"

    # Durable run records, one JSON object per line. Runs are evidence
    # (PLAN_V2 §26), so history outlives a browser session. Kept outside the
    # image on a mounted volume in Docker, hence the env override.
    runs_path: Path = Path(os.environ.get("RUNS_PATH", str(ROOT / "runs" / "runs.jsonl")))

    # Uploaded theses (PLAN_V4 §5): one folder per document holding its PDF,
    # extraction, audit and index. Never committed and never baked into an
    # image — a mounted volume in Docker, hence the env override.
    library_dir: Path = Path(os.environ.get("LIBRARY_DIR", str(ROOT / "library")))

    # --- document identity (from the title page, not inferred) -------------
    # Taken from the title page, not from the PDF metadata: that metadata
    # names a second author inherited from the template it was written in,
    # and an unverified field is not identity (hard rule 6).
    document_id: str = "karimov-2017-quranic-justice"
    document_author: str = "Karimov, D."
    document_year: str = "2017"
    document_title: str = (
        "The Qur’anic Concept of Justice (al-ʿAdl) from a Nursian Perspective"
    )
    document_short_title: str = "Karimov (2017), Qur’anic Concept of Justice thesis"

    # --- layout profile — MEASURED from this PDF, never guessed -------------
    # Body text is 12.0pt TimesNewRomanPSMT. Block quotations — the Qur’anic
    # passages the whole argument is built on — are 11.0pt and indented, so
    # the threshold sits at 11.0 to keep them. The footnote apparatus is
    # 9-10pt and its reference markers 7pt, all of which this drops.
    body_min_size: float = 11.0
    # The body size itself. Bold text at this size, in a heading face, is a
    # numbered section heading. It was a literal 12.0 inside ingest.py until
    # PLAN_V4, which would have been wrong for a thesis set in 11pt.
    body_size: float = 12.0

    # Running headers print the chapter title at y=36; body text starts at
    # y=71 at the earliest.
    header_band_y: float = 60.0

    # Printed page numbers sit at y0=794. The lowest-starting genuine block is
    # a footnote at y0=757. Getting this wrong costs every citation its page.
    footnote_band_y: float = 770.0

    # Heading scale, measured: 16pt bold = chapter title, 14pt bold = the
    # "Chapter N" line, 12pt bold = numbered section headings. The 12pt
    # headings are below heading_min_size, so the bold face is what
    # distinguishes them from body text.
    heading_min_size: float = 13.0
    heading_fonts: tuple[str, ...] = ("TimesNewRomanPS-BoldMT",)
    chapter_heading_min_size: float = 20.0
    section_heading_min_size: float = 15.0

    # Which printed feature carries the chapter:
    #   "heading"        — chapter titles printed at chapter_heading_min_size
    #   "running_header" — the header printed on every page
    # Both read structure the document itself prints; neither infers one.
    # This thesis prints the chapter title as a running header on every page,
    # which is the stronger signal: it is stored provenance, not inference.
    chapter_source: str = "running_header"

    # Printed-page map of the body, measured from data/canonical/pages.jsonl:
    # the body carries printed labels 1-258, and each sits on PDF page
    # (printed + 23). The gold-label checker (scripts/check_gold.py) verifies
    # the canonical extraction still agrees before any label is trusted. Two
    # body pages (PDF 66 and 67) carry no printed number, so labels 43 and 44
    # do not exist in the extraction.
    body_first_printed_page: int = 1
    body_last_printed_page: int = 258
    body_pdf_page_offset: int = 23

    # Chapters indexed as reference APPARATUS rather than as source claims.
    # A bibliography entry asserts nothing about the thesis's subject: it can
    # support "the thesis cites this work" and nothing else. Tagging rather
    # than excluding keeps bibliographic questions answerable while stopping a
    # cited title from being read as a claim the author made (hard rule 5).
    # The tag reaches the model in the evidence block and the reader in the
    # citation, so neither can mistake a reference list for an argument.
    apparatus_chapter_prefixes: tuple[str, ...] = ("Bibliography",)

    # --- embedding role ----------------------------------------------------
    # "openai" (hosted) or "local" (sentence-transformers, offline).
    embedding_provider: str = os.environ.get("EMBEDDING_PROVIDER", "openai")
    embedding_model: str = "text-embedding-3-large"
    local_embedding_model: str = os.environ.get("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
    embedding_batch_size: int = 64
    # Optional, for the cost estimate shown before an upload is embedded
    # (PLAN_V4 §6 stage 8). US dollars per million tokens for the configured
    # embedding model. Left unset, the estimate shows the token count only:
    # a price is never assumed.
    embedding_price_per_mtok: float | None = (
        float(os.environ["EMBEDDING_PRICE_PER_MTOK"])
        if os.environ.get("EMBEDDING_PRICE_PER_MTOK")
        else None
    )

    # --- generation role ---------------------------------------------------
    # Anthropic offers no embeddings endpoint, so the two roles necessarily
    # use different vendors. That is a real constraint, not an oversight.
    #
    # Default is Haiku, not Opus: the generation step here is constrained
    # extraction from a supplied evidence block, not open-ended reasoning, and
    # every question on a public demo spends money. Haiku 4.5 is $1/$5 per
    # MTok against Opus 5's $5/$25 — a 5x reduction on a ~4k-input,
    # ~700-output query ($0.0075 vs $0.0375). Override per-run when a harder
    # question warrants it; the model string is recorded in every run record,
    # so a cheaper default never silently rewrites the evidence of past runs.
    llm_provider: str = os.environ.get("LLM_PROVIDER", "anthropic")
    llm_model: str = os.environ.get("LLM_MODEL", "claude-haiku-4-5")
    # Optional (ADR 0019). Further models of the same provider that the Ask view offers for
    # a single question. Everything else keeps to `llm_model`.
    llm_model_choices: tuple[str, ...] = tuple(
        name.strip() for name in os.environ.get("LLM_MODEL_CHOICES", "").split(",") if name.strip()
    )
    llm_max_tokens: int = 16000
    # Optional (ADR 0008). The retrieval preview warns when the best passage found for
    # a section's question scores below this. A similarity score is a diagnostic, never
    # a confidence (hard rule 4): the warning says "look", and refuses nothing. No value
    # is shipped, because the right one depends on the embedding model and has to be
    # read off real questions; unset, the preview shows scores and no warning.
    preview_min_score: float | None = (
        float(os.environ["PREVIEW_MIN_SCORE"]) if os.environ.get("PREVIEW_MIN_SCORE") else None
    )
    # Optional (ADR 0008). The name of the person who publishes articles from this
    # app. An exported article says plainly when its source is another author's work;
    # with no owner set it names the source and claims nothing about whose it is.
    owner_name: str | None = os.environ.get("OWNER_NAME") or None
    # Optional, for the cost shown by `write_article.py --dry-run` (ADR 0005). US
    # dollars per million tokens for the configured generation model, input and
    # output. Left unset, the dry run shows calls and tokens only: a price is
    # never assumed.
    llm_price_input_per_mtok: float | None = (
        float(os.environ["LLM_PRICE_INPUT_PER_MTOK"]) if os.environ.get("LLM_PRICE_INPUT_PER_MTOK") else None
    )
    llm_price_output_per_mtok: float | None = (
        float(os.environ["LLM_PRICE_OUTPUT_PER_MTOK"]) if os.environ.get("LLM_PRICE_OUTPUT_PER_MTOK") else None
    )

    # The exploring agent (PLAN_V7 §14, ADR 0014). The most model calls one
    # exploration may make, and the most searches. Held by code: the model cannot
    # raise it. Each call's output is capped separately, below.
    explorer_max_steps: int = int(os.environ.get("EXPLORER_MAX_STEPS", "12"))
    explorer_step_max_tokens: int = 4000

    # --- local generation fallback (LLM_PROVIDER=ollama) --------------------
    # Removes the API dependency entirely, at a real cost in speed and in
    # instruction-following. Documented and tested, but not the default — see
    # ask._call_ollama for the measured reasoning.
    ollama_host: str = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    ollama_timeout: int = int(os.environ.get("OLLAMA_TIMEOUT", "300"))
    ollama_num_predict: int = int(os.environ.get("OLLAMA_NUM_PREDICT", "1200"))

    # --- chunking ----------------------------------------------------------
    chunk_target_tokens: int = 700
    chunk_max_tokens: int = 900
    chunk_overlap_tokens: int = 100
    chunk_min_tokens: int = 40

    # --- retrieval ---------------------------------------------------------
    top_k: int = 5
    # A question asked of several sources at once (PLAN_V7 §6) takes at most this many
    # passages from any one of them, so a long thesis cannot crowd out a short article.
    # Three is the number one published system uses (ADR 0013), not one measured here.
    per_source_passages: int = int(os.environ.get("PER_SOURCE_PASSAGES", "3"))

    @property
    def llm_models(self) -> tuple[str, ...]:
        """The models the Ask view offers: the configured one first, each once."""
        return tuple(dict.fromkeys((self.llm_model, *self.llm_model_choices)))

    @property
    def openai_api_key(self) -> str:
        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("OPENAI_API_KEY is not set in the environment.")
        return key

    @property
    def anthropic_api_key(self) -> str:
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set in the environment.")
        return key


settings = Settings()
