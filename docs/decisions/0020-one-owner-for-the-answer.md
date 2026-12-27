# ADR 0020 — One module owns what an answer is

Date: 27 December 2026. Status: accepted (decided with the researcher, question by question).
Extends ADR 0006 and ADR 0016.

## What was found

The list of an answer's fields was written out in eight places and the test for a refusal in four.
The copies had already disagreed once (ADR 0016). Only the evaluation checked an answer's shape, so
elsewhere an empty payload, or one with a made-up verdict, passed validation as grounded. Validation
and the evaluation had different rules for a page number: "page 12" passed the first.

## Decision

1. **`answer.py` holds the rules, for everyone**: the schema and its check, the fields a reader sees,
   handles, page numbers, validation and the refusal test. Other modules reach them through `ask`.
2. **It also gives a reading**, an answer's parts numbered and scrubbed, to the page, the copied
   text, the command line and the evaluation. Each keeps its own wording and layout. The article
   writer does not use it: it numbers notes across sections and leaves fields out.
3. **An answer with the wrong shape is a failed question.** The run record keeps the passages, the
   reason and what the model returned. Nothing is repaired or retried (hard rule 9). A drafted
   section or a suggested introduction or conclusion with the wrong shape fails the same way.
4. **A reopened answer is checked for shape only.** Its recorded verdict stands and the log is not
   rewritten. A saved article section that cannot be read is blocked, with the reason.
5. **One rule for page numbers**, the evaluation's wider one, everywhere: validation, article
   suggestions, sentence edits and the exploring agent's proposals.

## Consequences

- The evaluation counts "page 12" as a contract violation. A payload of the wrong shape is still
  malformed output with its raw text kept, but its error type is now always `SchemaViolation`, and it
  is counted as never having reached validation.
- The 22 answers recorded so far were validated again: no result changed. Their text on the command
  line, on the page and when copied is identical to before.
- A passage that itself says "see page 12", quoted by the model, fails validation, as "p. 12" did.

## Not done

- A blocked article section records the reason and not the raw answer: the article record's format
  is left alone.
- Text from the model that is not JSON at all is recorded as an error, without the text.
