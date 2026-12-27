# ADR 0017 — One run record, whichever shell asked

Date: 27 December 2026. Status: accepted (decided with the researcher, question by question).

## What was found

Only the web UI wrote to the run log. A question asked with `ask.py` or `main.py`, answered or
failed, left no trace, although runs are the project's evidence. `ask.py --json` printed a second
shape that had drifted from the logged one.

## Decision

1. **Every question asked from a shell is recorded**, failures included, in the one log.
   `asked_from` says which shell asked; a record without it is from the web UI.
2. **`runs.record` builds, redacts and writes the record.** A shell gives it the question, the
   manifests of the indexes searched and what came of it. `ask.run_query` records nothing: the
   evaluation and the article writer use it too, and keep their own records in their own formats.
3. **`ask.py --json` prints the record that was logged.** A failed question prints its record or one
   line of error, and exits with 1.
4. **The page shows command-line questions**, labelled, in the conversation and the past questions.
5. **Every question of several sources is one conversation**, each naming the sources it searched.
   Before, only questions of exactly the ready sources, in order, were shown, so the conversation
   vanished when another document became ready.
6. **A reopened answer names the model that gave it**, not the one configured now.
7. **One redaction rule**, `runs.error_text`, for errors in the run log, article records and the
   upload record. The evaluation uses the same `runs.redact`.

## Rejected

- **Recording only on request.** The run one forgets to record cannot be recovered.
- **One format for the evaluation and articles too.** They record different things, and the
  evaluation's files must stay comparable while results are being collected.

## Limits

- A failed question keeps no passages: the pipeline loses them when it raises. Its record is
  therefore not evidence that nothing was retrieved. *(Resolved by
  [ADR 0018](0018-a-failed-question-keeps-its-passages.md).)*
- A question cancelled in `main.py` with Ctrl+C is not recorded.
- Several-source questions are shown only while more than one source is ready.
