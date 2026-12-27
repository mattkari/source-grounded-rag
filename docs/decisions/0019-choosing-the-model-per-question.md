# ADR 0019 — The model can be chosen per question, in the Ask view only

Date: 27 December 2026. Status: accepted (decided with the researcher, question by question).

## Decision

1. **The Ask view offers a model picker** when `LLM_MODEL_CHOICES` lists further models of the
   configured provider. The configured model, `LLM_MODEL`, is always first and is the default. With
   no list the page is unchanged. No model name enters the code (hard rule 1), and the page cannot
   ask for a model that is not listed.
2. **The choice travels with the question**, as an argument to `ask.run_query`. It is not a change to
   the settings, which every open tab shares.
3. **It lasts for the open tab.** The app has no logins, so a remembered choice would be everyone's.
4. **The record names the model that was asked**, for a failed question too, and with the picker on
   show the page names the model under every answer.
5. **A model that fails, fails visibly.** Nothing falls back to another model and nothing is retried
   (hard rule 9).

## Why the Ask view only

- **The evaluation** must not mix models within a run; it keeps to the configured one.
- **An article** is many calls over several steps and may be resumed later, while its record names
  one model. Choosing per article would mean fixing the model when the article starts.
- `ask.py` and `main.py` take `LLM_MODEL` from the environment already.

## Limits

- The picker shows names and no prices: a price is never assumed. The list is what limits spending.
- A misspelled name is found only when it is first asked. Embedding the question is paid for.
- Embeddings are not part of the choice: an index is searched only with the model that built it.
