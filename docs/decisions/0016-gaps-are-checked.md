# ADR 0016 — What the collection does not cover is checked like the rest of an answer

Date: 27 December 2026. Status: accepted (the researcher's instruction). Extends ADR 0006.

## What was found

An answer has four fields of prose, and all four are shown to the reader. `ask.validate` read three
of them. The fourth, `unsupported_by_evidence`, was neither validated nor passed through
`scrub_handles`, so a raw handle or a page number the model had made up there was printed on the
command line, on the page and in the copied answer, on an answer reported as grounded. ADR 0006
names only the other three fields.

It was found by reading the code. None of the 22 answers recorded so far shows it.

## Decision

1. **The field is printed through `ask.substitute_markers`**, like the others. A handle the answer
   also cites becomes its note number; any other becomes `[unresolved note]`.
2. **The field is validated.** A handle that was not supplied, a malformed handle and a page number
   fail as `citation_hallucination`, `malformed_handle` and `invented_page_reference`.
3. **A handle there grounds nothing.** A gap says what the passages lack. An answer whose only
   handle is in a gap line still fails as `ungrounded_answer`, and the passage gets no note and is
   not a cited page in the evaluation.

## Consequences

- **The evaluation counts more.** "Any contract violation", its breakdown by type and "answers that
  also passed every validation check" now cover this field. The 22 recorded answers, 10 of them from
  the evaluation run of 25 December 2026, were validated again under the new rule: no result changed.
- **Articles share the validation.** A section is now blocked for a violation in this field, although
  an article does not print it; so is a second opinion, whose reason is written there.
- A valid handle used only in a gap line reads `[unresolved note]`. That is not a violation.

## Not done

`ask.PAGE_CLAIM_RE` still finds "p. 12" and not "page 12", in every field. An expected-failure test
in `tests/test_validate.py` records it.
