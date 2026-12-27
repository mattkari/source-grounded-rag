"""The answer contract: what an answer from the model is, and what makes it safe to show.

Everything that must be known about the payload the generation model returns is
here and nowhere else (ADR 0020): its schema, which of its fields a reader sees,
what an evidence handle and an invented page number look like, the checks it must
pass, and when it is a refusal. The pipeline, the shells, the evaluation and the
article writer all use these rules.

`read` goes one step further, for the shells and the evaluation: it returns an
answer's parts with its notes numbered and every handle resolved or scrubbed.
How the parts are laid out, and in what words, is each shell's own business. An
article numbers its notes across sections, so it does not use `read`.

Nothing here calls a model, reads a file or resolves a page. Evidence items are
used only through their `handle`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "evidence_sufficiency": {
            "type": "string",
            "enum": ["sufficient", "partial", "insufficient"],
        },
        "answer": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "limitations": {"type": "array", "items": {"type": "string"}},
        "ai_interpretation": {"type": "array", "items": {"type": "string"}},
        "unsupported_by_evidence": {"type": "array", "items": {"type": "string"}},
        "citations_used": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "evidence_sufficiency",
        "answer",
        "limitations",
        "ai_interpretation",
        "unsupported_by_evidence",
        "citations_used",
    ],
    "additionalProperties": False,
}

# The fields whose prose may cite a passage, and all the fields a reader is shown. What the
# collection does not cover is shown too, but it supports no claim (ADR 0016).
CITED_FIELDS = ("answer", "limitations", "ai_interpretation")
PRINTED_FIELDS = (*CITED_FIELDS, "unsupported_by_evidence")
# Notes are numbered through the interpretation before the limits.
_NUMBERING = ("answer", "ai_interpretation", "limitations")

MARKER_RE = re.compile(r"\[E(\d+)\]")
# Any bracket whose content opens like a handle. Exactly `[En]` is a handle; anything
# else that opens this way ("[E1, E2]", "[E1-E3]", "[e4]") is a malformed one (ADR 0006).
_BRACKET_RE = re.compile(r"\[([^\[\]]*)\]")
_LOOKS_LIKE_HANDLE = re.compile(r"\s*[Ee]\s*\d")
_HANDLE_BODY = re.compile(r"E\d+")
UNRESOLVED_NOTE = "[unresolved note]"
SUPERSCRIPTS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")

# A page reference written in prose: "p. 3", "pp. 12–14", "page 7". Arabic numbers
# only — roman numerals would match ordinary words.
PAGE_CLAIM_RE = re.compile(r"\b(?:pp?\.|pages?)\s*(\d{1,4})(?:\s*[–-]\s*(\d{1,4}))?", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Shape
# ---------------------------------------------------------------------------


class SchemaViolation(Exception):
    """The model returned something that is not an answer; the message says how.
    `result` is what it returned, unchanged: it is evidence, and is never repaired."""

    def __init__(self, problems: list[str], result: object) -> None:
        super().__init__("; ".join(problems))
        self.result = result


def shape_problems(value: object, schema: dict = ANSWER_SCHEMA, where: str = "result") -> list[str]:
    """How a payload departs from the schema. Supports exactly the JSON Schema
    keywords that schema uses."""
    if "anyOf" in schema:
        if any(not shape_problems(value, option, where) for option in schema["anyOf"]):
            return []
        return [f"{where}: matches none of the allowed types"]

    kind = schema.get("type")
    if kind == "null":
        return [] if value is None else [f"{where}: expected null"]
    if kind == "string":
        if not isinstance(value, str):
            return [f"{where}: expected a string"]
        if "enum" in schema and value not in schema["enum"]:
            return [f"{where}: not one of {schema['enum']}"]
        return []
    if kind == "array":
        if not isinstance(value, list):
            return [f"{where}: expected an array"]
        problems: list[str] = []
        for index, element in enumerate(value):
            problems += shape_problems(element, schema.get("items", {}), f"{where}[{index}]")
        return problems
    if kind == "object":
        if not isinstance(value, dict):
            return [f"{where}: expected an object"]
        problems = [f"{where}: missing `{name}`" for name in schema.get("required", []) if name not in value]
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            extra = sorted(str(name) for name in value if name not in properties)
            if extra:
                problems.append(f"{where}: {len(extra)} unexpected field(s)")
        for name, subschema in properties.items():
            if name in value:
                problems += shape_problems(value[name], subschema, f"{where}.{name}")
        return problems
    return []


def require_shape(result: object) -> None:
    problems = shape_problems(result)
    if problems:
        raise SchemaViolation(problems, result)


# ---------------------------------------------------------------------------
# What it says
# ---------------------------------------------------------------------------


def texts(result: dict, fields: tuple[str, ...] = CITED_FIELDS) -> list[str]:
    """The prose of these fields, line by line, in their order."""
    found = []
    for name in fields:
        value = result.get(name)
        found += [value] if isinstance(value, str) else [t for t in value or [] if isinstance(t, str)]
    return found


def is_refusal(result: dict) -> bool:
    """No answer is given, whatever else the payload says."""
    return result.get("evidence_sufficiency") == "insufficient" or result.get("answer") is None


def malformed_handles(text: str) -> list[str]:
    """Brackets that open like an evidence handle and are not exactly one `[En]`."""
    return [
        match.group(0) for match in _BRACKET_RE.finditer(text)
        if _LOOKS_LIKE_HANDLE.match(match.group(1)) and not _HANDLE_BODY.fullmatch(match.group(1))
    ]


def scrub_handles(text: str) -> str:
    """The renderers' last guard: no bracket that looks like a handle is shown to a
    reader. Validation should already have stopped it; this holds if it did not.
    The bracket is replaced by a fixed marker; no other character is changed."""
    return _BRACKET_RE.sub(
        lambda match: UNRESOLVED_NOTE if _LOOKS_LIKE_HANDLE.match(match.group(1)) else match.group(0), text
    )


# ---------------------------------------------------------------------------
# Post-generation validation (blocking) — PLAN_V2 §13.5
# ---------------------------------------------------------------------------


def validate(result: dict, items: list) -> list[str]:
    failures: list[str] = []
    supplied = {item.handle for item in items}

    cited = " ".join(texts(result, _NUMBERING))
    printed = " ".join(texts(result, PRINTED_FIELDS))
    # A handle among the gaps must exist like any other, but it grounds nothing.
    used = {f"E{n}" for n in MARKER_RE.findall(cited)} | {
        c.strip("[]") for c in result.get("citations_used", [])
    }
    named = used | {f"E{n}" for n in MARKER_RE.findall(printed)}
    unresolvable = sorted(u for u in named if u not in supplied)
    if unresolvable:
        failures.append(f"citation_hallucination: {unresolvable} not in the evidence set")

    # A joined bracket resolves to nothing, yet `citations_used` may still list its
    # parts, so the check above passes. Without this one the bracket is printed raw:
    # an opaque handle in front of the reader, on a sentence with no note at all.
    malformed = malformed_handles(printed)
    if malformed:
        failures.append(
            f"malformed_handle: {malformed} is not a single [En] marker; one handle per bracket"
        )

    sufficiency = result.get("evidence_sufficiency")
    if sufficiency == "insufficient":
        if result.get("answer") is not None:
            failures.append("contract: insufficient requires answer=null")
        if result.get("citations_used"):
            failures.append("contract: insufficient requires empty citations_used")
    if sufficiency == "partial" and not result.get("limitations"):
        failures.append("contract: partial requires non-empty limitations")

    # A claim of sufficiency with nothing cited is ungrounded prose, whatever
    # its provenance. Without this check an answer that never references the
    # evidence it was given passes validation and is presented as
    # source-grounded — the exact failure this project exists to prevent.
    # Observed from a small local model, which produced fluent text carrying no
    # [En] handle at all.
    if sufficiency in {"sufficient", "partial"} and not used:
        failures.append(
            f"ungrounded_answer: evidence_sufficiency={sufficiency} but no evidence handle "
            "was cited in the answer, interpretation or limitations"
        )

    # The model never receives a page number, so any it emits is fabricated.
    invented = [match.group(0) for match in PAGE_CLAIM_RE.finditer(printed)]
    if invented:
        failures.append(f"invented_page_reference: model emitted {invented}")

    return failures


# ---------------------------------------------------------------------------
# An answer as a reader is given it
# ---------------------------------------------------------------------------


def assign_order(result: dict, items: list) -> dict[str, int]:
    """Handle -> note number, by first use."""
    supplied = {item.handle for item in items}
    order: dict[str, int] = {}
    for n in MARKER_RE.findall(" ".join(texts(result, _NUMBERING))):
        handle = f"E{n}"
        if handle in supplied and handle not in order:
            order[handle] = len(order) + 1
    return order


def substitute_markers(text: str, order: dict[str, int]) -> str:
    def swap(match: re.Match) -> str:
        n = order.get(f"E{match.group(1)}")
        return str(n).translate(SUPERSCRIPTS) if n else match.group(0)

    return scrub_handles(MARKER_RE.sub(swap, text))


@dataclass(frozen=True)
class Reading:
    """An answer's parts, safe to show: notes numbered, no raw handle left."""
    sufficiency: str
    refused: bool
    answer: str | None                 # None when refused
    limits: list[str]
    gaps: list[str]                    # what the collection does not cover
    interpretation: list[str]          # the model's inference, never the author's position
    notes: list[tuple[int, object]]    # (note number, evidence item), in number order


def read(result: dict, items: list) -> Reading:
    order = assign_order(result, items)
    by_handle = {item.handle: item for item in items}

    def shown(name: str) -> list[str]:
        return [substitute_markers(line, order) for line in texts(result, (name,))]

    refused = is_refusal(result)
    return Reading(
        sufficiency=result["evidence_sufficiency"],
        refused=refused,
        answer=None if refused else substitute_markers(result["answer"], order),
        limits=shown("limitations"),
        gaps=shown("unsupported_by_evidence"),
        interpretation=shown("ai_interpretation"),
        notes=[(n, by_handle[handle]) for handle, n in order.items()],
    )
