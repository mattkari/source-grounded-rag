"""Interactive CLI for the source-grounded research assistant.

    python main.py                     # interactive loop
    python main.py --verbose-provenance
    python main.py -k 8

This is a shell, not a pipeline. Every question goes through ask.run_query —
the same retrieval, generation, validation, and citation resolution that
`python ask.py "<question>"` uses. Nothing about grounding, refusal,
interpretation labelling, or footnotes is reimplemented here.
"""

from __future__ import annotations

import argparse
import sys

import ask
import runs
from config import settings

EXIT_WORDS = {"exit", "quit", "q", ":q", "\\q"}
HELP_WORDS = {"help", "?", "\\h"}

BANNER = """\
╭──────────────────────────────────────────────────────────────────────────╮
│  Source-Grounded Research Assistant — interactive mode                   │
╰──────────────────────────────────────────────────────────────────────────╯
Collection : {title}
Index      : {chunks} passages · {model} · {dim}d
Answers are grounded in this collection only. When the collection lacks
evidence, the assistant refuses rather than filling the gap.

Type a question, or "exit" to quit ("help" for commands).
"""

HELP = """\
Commands
  exit | quit | q     leave the session
  help | ?            this message
  verbose             toggle chunk ids + verbatim passages under footnotes
Anything else is treated as a question against the collection.
"""


def read_question(prompt: str = "> ") -> str | None:
    """Return the next question, or None when the user is done.

    Ctrl+D (EOF) and Ctrl+C both end the session cleanly — no stack trace.
    """
    try:
        return input(prompt)
    except EOFError:
        print()
        return None
    except KeyboardInterrupt:
        print("\n(interrupted)")
        return None


def keep(question: str, manifest: dict, **what) -> None:
    """Write the question to the run log, and say so if that fails (ADR 0017)."""
    problem = runs.write_problem(runs.record(question=question, manifests=[manifest], shell=runs.MAIN, **what))
    if problem:
        print(f"!! this question could not be saved to the run log: {problem}", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Interactive query loop over the authorised research collection."
    )
    parser.add_argument("-k", "--top-k", type=int, default=settings.top_k)
    parser.add_argument(
        "--verbose-provenance",
        action="store_true",
        help="start with chunk ids and verbatim passages shown under each footnote",
    )
    parser.add_argument(
        "--document",
        default=None,
        help="id of an uploaded thesis (default: the built-in thesis)",
    )
    args = parser.parse_args()

    document = None
    if args.document:
        import upload  # only needed for an uploaded thesis; pulls in the PDF tools

        try:
            document = upload.find_document(args.document)
        except upload.UploadRefused as exc:
            print(exc, file=sys.stderr)
            return 1

    # Loaded once for the whole session, not per question.
    try:
        vectors, chunks, manifest = ask.load_index(document)
    except SystemExit as exc:
        print(exc, file=sys.stderr)
        return 1

    verbose = args.verbose_provenance
    print(
        BANNER.format(
            title=document.short_title if document else settings.document_short_title,
            chunks=manifest["chunk_count"],
            model=manifest["embedding_model"],
            dim=manifest["embedding_dim"],
        )
    )

    asked = 0
    while True:
        question = read_question()
        if question is None:
            break

        question = question.strip()
        if not question:
            continue
        if question.lower() in EXIT_WORDS:
            break
        if question.lower() in HELP_WORDS:
            print(HELP)
            continue
        if question.lower() == "verbose":
            verbose = not verbose
            print(f"verbose provenance: {'on' if verbose else 'off'}\n")
            continue

        try:
            outcome = ask.run_query(question, vectors, chunks, args.top_k, document)
        except KeyboardInterrupt:
            # Abandon this question, keep the session alive.
            print("\n(cancelled)\n")
            continue
        except (Exception, SystemExit) as exc:  # provider error, refusal, malformed output, network
            # Never swallow a failure: report it and keep the loop usable.
            keep(question, manifest, error=exc)
            print(f"\n!! query failed: {runs.error_text(exc)}\n", file=sys.stderr)
            continue

        keep(question, manifest, outcome=outcome)
        asked += 1
        print()
        print(outcome.rendered(verbose))

        if not outcome.grounded:
            print("\n" + "!" * 74)
            print("VALIDATION FAILED — this answer is not certified grounded:")
            for failure in outcome.failures:
                print(f"  ✗ {failure}")
            print("!" * 74)
        print()

    print(f"\nSession ended — {asked} question(s) asked. Goodbye.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
