# ADR 0018 — A failed question keeps the passages it had found

Date: 27 December 2026. Status: accepted (the researcher's decision).

## What was found

When the model call failed, the exception left `ask.run_query` without the passages already
retrieved. The evaluation recorded that question's retrieval as not measured, although it had been
done, and worked out where the failure happened by reading the traceback. The run log recorded an
empty evidence list, which reads as "nothing was found".

## Decision

1. **`ask.run_query` raises one failure, `QuestionFailed`.** It carries the stage that failed
   (retrieval, generation or validation), the passages found by then and the error itself.
2. **A question that fails after retrieval counts towards recall.** Its passages are recorded and
   measured like any other's. This covers a provider error, a refusal by the provider, and output
   that is not JSON or that validation cannot read. Only a question whose retrieval itself failed is
   "not measured". It stays in every denominator, as before, and it still cites nothing.
3. **The run log keeps the passages too**, and `failed_at` names the stage.
4. **Nothing is retried** (hard rule 9). Tests count the calls.

## Why raised and not returned

A failed outcome returned like an answer would have to be checked for by every caller, and one that
forgot would treat a failure as an answer. An exception cannot be mistaken for one.

## Consequences

- **Recall can be higher than under the old rule** in a run with failed questions, because a gold
  page found before the failure now counts. Runs recorded under the two rules are comparable only if
  no question failed. The one recorded run, of 25 December 2026, had no failure, so it stands.
- The recorded error type and message are those of the original error, as before.

## Not done

- The article writer's own records of a failed section are unchanged.
- The web UI shows a failed question's error and not its passages; they are in the log.
