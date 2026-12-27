# Retrieval-Augmented Generation (RAG) for Source-Grounded Scholarly Research and Literature Reviews

A research prototype investigating whether Retrieval-Augmented Generation can support scholarly
research and literature reviews while reducing — and helping researchers detect — AI-generated
hallucination. The system is a **scholarly research assistant, not a general-purpose chatbot**: it
answers questions using evidence retrieved from an authorised research collection (currently one
doctoral thesis — Karimov (2017), *The Qur’anic Concept of Justice (al-ʿAdl) from a Nursian
Perspective*, Durham — English only), preserves
attribution and qualification, presents disagreement rather than resolving it, labels its own
interpretation as interpretation, and provides citations traceable to a specific page. Its central
commitment is **source-grounded refusal**: when the collection does not contain sufficient evidence,
the system says so instead of filling the gap from general model knowledge. The AI analyses; the
researcher decides.

The corpus is intentionally small for a conference demonstration, but the architecture is
corpus-agnostic — another researcher should be able to replace the documents with a different
scholar's thesis, articles, books, or policy documents without rewriting the core RAG pipeline.

**Full architecture and implementation plan:** [`docs/plans/PLAN_V2.md`](docs/plans/PLAN_V2.md)

**Status:** Demo vertical slice implemented and running end to end — PDF ingestion, chunking with
page-accurate provenance, embeddings, brute-force retrieval, and grounded generation with refusal.
All three entry points are on `main`: the single-question CLI (`ask.py`), the interactive CLI
(`main.py`) and the Streamlit web UI (`app.py`, merged in PR #1). The full Sprint 1–7 structure in
`PLAN_V2.md` remains outstanding.

The corpus is swappable: which document is indexed, and the measured layout constants needed to
extract it, are a profile in `config.py` — see [`docs/decisions/`](docs/decisions/). A second
calibrated corpus (Leung (2019), *Who Will Govern Artificial Intelligence?*) is kept on
`feature/swap-corpus-leung` as a working fallback.

**Command reference:**

```bash
python ingest.py                                  # build index/ from the configured PDF (run once)
streamlit run app.py                              # web chat UI (conference demo)
python main.py                                    # interactive question loop
python ask.py "<question>"                        # single question
python ask.py --verbose-provenance "<question>"   # + chunk ids and verbatim passages
python ask.py --json "<question>"                 # print the run record that was logged
```

`ask.py`, `main.py` and `app.py` are three shells over one pipeline — `ask.run_query()`. Retrieval,
grounded generation, validation and citation resolution exist in exactly one place; the entry points
differ only in how they present the result. The same question therefore produces the same retrieval
diagnostics and the same sufficiency verdict in all three, whatever the surface.

---

## Getting started

Steps 1–3 are needed once, whichever interface you intend to use.

### 1. Install the dependencies

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install streamlit anthropic openai numpy python-dotenv pymupdf tiktoken
```

Python 3.11+. `pymupdf` and `tiktoken` are used by ingestion only; the three query entry points need
the rest.

### 2. Provide credentials

Two independent model roles, so two keys. Put them in a `.env` file at the repository root (never
committed) or export them in the shell:

```bash
# .env
OPENAI_API_KEY=...        # embedding role — the index is built with text-embedding-3-large
ANTHROPIC_API_KEY=...     # generation role
```

Anthropic offers no embeddings endpoint, so the two roles necessarily use different vendors. Both
keys are read at startup, from the environment only; nothing key-shaped is ever written to source,
prompts, logs or run records.

### 3. Build the index

```bash
python ingest.py
```

Reads the PDF named by `pdf_path` in `config.py`, writes the canonical per-page extraction to
`data/canonical/` and the index to `index/` (`vectors.npy`, `chunks.json`, `manifest.json`). It
prints what it found — pages, chapters, section segments, chunk count — and flags any page whose
printed number could not be resolved rather than guessing it. Embedding is batched (64 chunks per
API call), so this is the one step that takes a noticeable while; the current run is 288 pages →
266 chunks.

Run this once. Re-run it only after changing the PDF, the chunking parameters or the embedding
model — the query entry points refuse to start if the index was built with a different embedding
model than the one currently configured.

### 4. Ask a question

Pick whichever interface fits the audience: the web UI for a live demonstration, the interactive CLI
for a working session, `ask.py` for a scripted or single question.

---

## Using the web chat UI (`app.py`)

A minimal Streamlit chat interface for demonstrating the assistant to a non-technical audience. It
runs locally on the presenter's machine: no authentication, no deployment configuration, and no
persistence beyond the browser session.

**Step 1 — check the prerequisites.** `index/` must exist (step 3 above) and both API keys must be
in the environment (step 2). The UI embeds your question and calls the generation model on every
turn, so it is not usable offline.

**Step 2 — start the server.**

```bash
streamlit run app.py                            # opens http://localhost:8501
streamlit run app.py --server.port 8080         # if 8501 is already taken
streamlit run app.py --server.headless true     # start without opening a browser
```

Streamlit prints a Local URL and a Network URL. The Network URL works from another device on the
same network — useful for driving the demo from a phone or a second laptop.

**Step 3 — confirm the collection loaded.** The page header shows the document short title and the
number of indexed passages (`Karimov (2017), Qur’anic Concept of Justice thesis — 266 indexed
passages`). If the
index is missing or was built with a different embedding model you get a plain notice saying no
questions can be answered yet, with the technical reason under *Technical details (for evaluators)*.
Fix the index, then reload the page.

**Step 4 — ask.** Type into the chat box at the bottom and press Enter. The first question is slower
than the rest — the index is loaded once per server process and cached, not once per question. A
typical grounded answer takes a few tens of seconds, most of it generation.

**Choosing the model (optional).** List further models of the same provider in `.env`, separated by
commas, as `LLM_MODEL_CHOICES`. The Ask view then offers a *Model* picker, with `LLM_MODEL` as the
default, and names the model under every answer. The choice lasts for the open tab and applies to
questions asked there only: articles, the command line and the evaluation use `LLM_MODEL`. If a model
fails, the question is recorded as failed and no other model is tried. Anyone who can open the page
can use any model on the list. See
[`docs/decisions/0019-choosing-the-model-per-question.md`](docs/decisions/0019-choosing-the-model-per-question.md).

**Step 5 — read the answer.** The default view carries the answer and its sources; the technical
material is one click away rather than hidden:

- **The answer** renders as ordinary prose with superscript reference markers, followed by a
  `Sources:` line resolved to printed page numbers (`Sources: [1] pp. 28–29, [2] pp. 30–31`).
  Every page number comes from stored provenance — the generation model never emits one.
- **Show full citation details** expands each reference to author, year, chapter, section and pages.
- **Reference-list sources are labelled.** The bibliography is indexed so that questions about what
  the thesis *cites* can be answered, but it is tagged as apparatus: the model is told it supports
  only bibliographic claims, and any citation drawn from it is marked *(reference list)*. A cited
  title is never treated as evidence of its own contents.
- **Limits of this answer** and **Not covered by the collection** state what the retrieved evidence
  does and does not support.
- **AI interpretation** appears as a separate labelled callout when the assistant draws its own
  inference. That is the assistant reasoning, not the author's published position, and it is marked
  as such rather than blended into the prose.
- **A refusal** appears as a plain, non-alarming notice when the collection lacks sufficient
  evidence. This is correct behaviour, not a failure — and it is phrased as a statement about the
  collection, not about the world. Worth demonstrating deliberately: ask something the thesis does
  not cover.
- **Technical details (for evaluators)** holds the retrieval table (evidence handle, similarity
  score, pages, chapter/section), the evidence-sufficiency verdict, the generation model, the prompt
  hash and the passage count. Similarity scores are diagnostics; they are never a confidence
  measure, and never the sole basis for a refusal.
- **A validation failure** is reported in plain language above the technical section, with the
  specific failed checks listed inside it. Provider, authentication and network errors are reported
  the same way — a short sentence, with the exception text one click away rather than a traceback.

**Step 6 — stop the server** with `Ctrl+C`. Conversation history lives in the browser session, so
reloading the page clears it; that is the quickest way to start a demo from a clean slate.

## Using the interactive CLI (`main.py`)

A question loop over the same pipeline, for a working session rather than a presentation.

```bash
python main.py                              # start the session
python main.py --verbose-provenance         # start with chunk ids and verbatim passages shown
python main.py -k 8                         # retrieve 8 passages per question instead of 5
```

The banner confirms the collection, passage count, embedding model and vector dimension. Then type a
question at the `>` prompt. In-session commands:

| Input | Effect |
|---|---|
| `help`, `?`, `\h` | list the commands |
| `verbose` | toggle chunk ids and verbatim passages under each footnote |
| `exit`, `quit`, `q`, `:q`, `\q` | end the session |
| anything else | treated as a question against the collection |

`Ctrl+C` cancels the question in flight, `Ctrl+D` ends the session — both cleanly, without a stack
trace. The index is loaded once for the whole session, so only the first question pays that cost.
On exit the session reports how many questions were asked.

## Asking a single question (`ask.py`)

For scripted use, evaluation runs and quick checks.

```bash
python ask.py "What does the thesis say about the role of transparency in corporate governance?"
python ask.py --verbose-provenance "<question>"   # chunk ids + verbatim passages under each footnote
python ask.py -k 8 "<question>"                   # retrieve 8 passages instead of the default 5
python ask.py --json "<question>"                 # the logged run record instead of prose
```

The default output is the rendered answer with numbered footnotes resolving to chapter, section and
printed pages. `--verbose-provenance` adds the chunk id and the verbatim retrieved passage under
each footnote — use it when you need to check an answer against the source by eye.

Every question asked here or in `main.py` is written to the run log (`runs/runs.jsonl`), marked with
the command that asked it, and appears in the web UI's history of that document.

`--json` prints the record that was logged: question, generation model, embedding model, prompt hash, corpus
text hash, every retrieved handle with its chunk id and score, the structured result and any
validation failures. That is the form to keep as evidence of a run.

**Exit codes:** `0` when the answer passed validation, `1` when it did not or when the question
failed; a failed question is recorded with its error. A validation failure is
a recorded research result, never a silent retry — the failed checks are printed under a
`VALIDATION FAILED` banner, and the answer is not certified as source-grounded.

## Running it continuously (Docker)

For hosting the web UI permanently — on a Raspberry Pi or any other always-on machine:

```bash
cp .env.example .env && chmod 600 .env    # then fill in the two API keys
docker compose up -d --build
```

Full guide, including the 64-bit-OS requirement and how to reach the service safely:
[`docs/deployment/raspberry-pi.md`](docs/deployment/raspberry-pi.md).

Two things worth knowing before deploying:

- **It binds to `127.0.0.1` by default.** The app has no authentication and every question spends
  money on two APIs, so it is not published to the network until you change `BIND_ADDRESS`.
- **Credentials never enter the image.** They are read at run time from `.env` on the host, because
  anything set with `ENV` or `ARG` in a Dockerfile is readable via `docker history`.

The container needs neither the source PDF nor the ingestion dependencies: `index/` is committed, so
a deployed container queries it directly and never re-ingests.

## Adding another thesis

The system was built around one thesis. `docs/plans/PLAN_V4.md` adds a way to bring in another:
upload its PDF in the web UI, read an audit of the extraction, confirm who wrote it, and approve.
One thesis is active at a time and each question searches only that one.

**Status: implemented, not yet trialled on a second real thesis.** The automatic measurement was
calibrated on the built-in thesis and on synthetic layouts only. Until it has been run on theses
you choose, treat every upload's review report as the safeguard it is meant to be.

1. **Upload** — *Thesis library* in the sidebar. Theses with a text layer only; a scan, an
   encrypted file or a non-PDF is refused with the reason. The same file is never ingested twice.
2. **Measure** — `layout.py` derives the layout profile that used to be measured by hand: type
   sizes, where the running header and page number sit, which printed feature carries the chapter.
   Each value comes with its evidence. A value that cannot be measured is left empty and flagged;
   nothing is guessed.
3. **Audit** — `audit.py` checks the extraction against the PDF itself: every stored page label is
   printed on its page, every word of every passage is on the pages it claims, and no passage
   crosses a chapter. The report gives counts, never a score.
4. **Identity** — author, year and title are proposed from the title page for you to correct.
   Nothing is cited until you confirm them.
5. **Decide** — you approve or reject. There is no pass mark. One thing cannot be approved: a
   passage whose words are not on its claimed pages, because that citation would be false.
6. **Embed** — only after approval, and only after you accept the token count (and the cost, if
   `EMBEDDING_PRICE_PER_MTOK` is set). What is embedded is proved to be what was audited.

```bash
python scripts/measure_thesis.py path/to/thesis.pdf   # measure and audit; writes nothing, calls no API
python scripts/measure_thesis.py --builtin            # the same on the built-in thesis, compared with what is committed
python ask.py --document thesis-<id> "<question>"     # ask an uploaded thesis from the command line
```

What to know before relying on it:

- **An upload is ingested and audited, not evaluated.** The audit shows the extraction is faithful
  to the PDF. Whether answers are correct is measured only for the built-in thesis.
- **The built-in thesis is frozen.** Its index is never rewritten, it cannot be removed, and the
  evaluation runs against it alone.
- **Uploads stay on your machine** in `library/`, which git ignores and Docker mounts but never
  copies into an image. *Remove this thesis* deletes the PDF, the extraction and the index.
- **A thesis with no printed page numbers** can be ingested, but every citation of it reads
  `PDF p. N [VERIFY]`.
- The measurement rules, their cut-offs, and what running them on the built-in thesis revealed are
  in [`docs/decisions/0003-automatic-layout-measurement.md`](docs/decisions/0003-automatic-layout-measurement.md).

### Journal articles and book chapters

The library also takes an article (`docs/plans/PLAN_V7.md` §5): choose "A journal article or book
chapter" when you upload. The stages are the same, with four differences.

- **Columns are measured.** A two-column article is read down the left column and then the right.
  The audit lists any page whose reading order could not be established; read the passages from
  those pages against the PDF before you cite them.
- **The reference list is found by its heading** ("References", "Bibliography", "Works cited") and
  indexed as reference apparatus, never as the author's argument.
- **Identity comes from the first page**: the title, the block under it as authors, the year, and a
  DOI if one is printed. You correct and confirm them, and may add the journal, volume, pages and
  DOI. Nothing is looked up online.
- **No chapter is invented.** A citation of an article gives its section and printed page.

### Asking several sources at once

A question can be asked of more than one ready document (`docs/plans/PLAN_V7.md` §6):

```bash
python ask.py --document thesis-<id> --document article-<id> "<question>"
```

- The question is embedded once. Each source is ranked by itself and gives at most
  `PER_SOURCE_PASSAGES` passages (default 3), so a long thesis cannot crowd out a short article.
  The best `top_k` of those are shown to the model.
- It is the same model call and the same validation. One instruction is added
  (`prompts/collection_v1.md`): name the author of the passage behind each claim, keep the sources
  apart, and do not say that sources agree unless each is shown saying it.
- Every note names its own source, and the run record lists the source of every passage.
- A question of one document is sent and recorded exactly as before, and the evaluation never uses
  a collection.

In the web app, the Ask view offers "Ask all N ready sources at once" when more than one document
is ready. Such a question has its own conversation and history, separate from any one document's.

Scores from different documents are merged as if comparable. That is an assumption, and a score is
still a diagnostic, never a confidence. **Not verified:** whether a model keeps sources apart when
told to; no live call has been made.

**Status: implemented, and tried on three real open-access articles** (two journal layouts and one
conference layout; measurement, extraction and audit only, no model call). Reading order was right
on every page checked. Six defects were found and fixed, among them body lines silently dropped
and page numbers not read from a journal's footer line. Known and not fixed: subscripts and other
small type inside a sentence are dropped, the title block becomes one long heading, and figures
and tables leave fragments. The audit proves a passage's words are on its pages; it cannot tell
whether words are missing or columns out of order, so read an article's first passages against
its PDF. The rules, what the real articles showed, and the limits are in
[`docs/decisions/0015-article-ingestion.md`](docs/decisions/0015-article-ingestion.md).

## Drafting an article from the thesis

[`docs/plans/PLAN_V6.md`](docs/plans/PLAN_V6.md). The article writer turns what a thesis says into a
draft for general readers in which every claim carries a note back to a printed page. It drafts; you
decide and publish. Nothing is posted anywhere.

**In the web app**, choose **Write** in the bar at the top, which stays in view as you scroll. The
article is made in five steps, one on screen at a time, and Back keeps what you typed:

1. **Outline**: pick a topic from the chapters the thesis prints (or your own), write the title and
   three to six sections. The outline can be filled from the chapter's own section titles, as
   summaries or as steps in an argument (define, explain how, compare, consequences, what is not
   covered). No model is involved.
2. **Frame and options**: your own introduction, transitions and conclusion if you have them;
   commentary and the editorial pass on or off.
3. **Draft**: read the plan and the number of model calls it will make. **Preview** shows which
   pages each section's question would draw on, with their scores, before anything is paid for.
4. **Review**: one sentence at a time, with each note it carries, beside the sentences of the cited
   passage that share most of its words. Judge it *supports*, *partly* or *does not*; **edit or
   delete** it there. A sentence with no note is held back until you delete it or keep it as your
   own words. A claim the passage gives to a named person is flagged when the sentence drops the name.
   After your own verdict on a sentence you can ask the model for a **second opinion** on it (one
   call). It is shown as the model's reading, never changes your verdict, and counts for nothing
   in the article's status or export ([ADR 0011](docs/decisions/0011-second-opinion.md)).
   Below the sentences, **terms used in more than one section** are listed with every sentence that
   uses them, so a term that means two things in two places can be seen
   ([ADR 0009](docs/decisions/0009-terms-across-sections.md)).
5. **Finish**: ask for a suggested introduction or conclusion, drawn only from the article's own
   text, and edit it; then **Copy for Medium** or **Download Markdown**.

**Export is locked until the article is reviewed**: every sentence judged, none judged *does not*,
no sentence without a note left undecided. The export opens with the AI disclosure and names the
source, has no draft line, and lists compact sources. What leaves the app is what the record shows
([ADR 0008](docs/decisions/0008-checkable-articles.md)). Set `OWNER_NAME` so the disclosure says
whether the source is your own work or another author's.

The article and its record are saved after every step and a saved article can be reopened. With
Docker, `compose.yaml` mounts `./output` so drafts outlive the container. Every answer in **Ask**
has a **Copy the answer** button that copies the question, the answer and its sources
([ADR 0007](docs/decisions/0007-steps-navigation-copy.md)).

**From the command line**, with the same pipeline and the same records as the web view:

```bash
python write_article.py --topics                       # what the thesis covers; no model call
python write_article.py --title "<your title>" --outline outline.txt --dry-run
python write_article.py --title "<your title>" --outline outline.txt
python write_article.py --title "<your title>" --outline outline.txt --editorial --frame generate
python write_article.py --title "<your title>" --outline outline.txt --dry-run --preview   # pages and scores per section
python write_article.py --list                         # saved articles, and which are unfinished
python write_article.py --resume <article-id>          # finish an interrupted draft
python write_article.py --export <article-id>          # medium.md and medium.html, once reviewed; no model call
python write_article.py --trace <article-id>           # every step the article went through; no model call
```

### Letting an agent explore first (optional)

Instead of writing the outline yourself, you can give a topic and let the model explore the source
and propose one (`PLAN_V7.md` §14, ADR 0014). In the Write view, tick "Let an agent explore the
source and propose an outline"; on the command line:

```bash
python write_article.py --explore "<your topic>" --dry-run       # the budget and its cost ceiling; sends nothing
python write_article.py --explore "<your topic>"                 # explores, prints the proposal, saves its record
python write_article.py --explore "<your topic>" --explore-repeat 3   # three runs, and how many passages they share
python write_article.py --from-exploration <record.json> --title "<your title>"   # draft from the proposal as it stands
```

What the agent may do is narrow on purpose:

- It chooses its own searches, up to a limit the code holds (`EXPLORER_MAX_STEPS`, 12 model calls
  and as many searches) and a token ceiling shown before anything is sent.
- It ends with a **proposal**: a theme, three to six sections, and the passages for each. A proposal
  that names a passage no search returned is blocked whole.
- Nothing is drafted until you use the proposal. You may reword headings and questions and drop
  sections or passages first; what you changed is recorded.
- Each section is then drafted **only from the passages you approved**, by the same model call,
  validation, checks and sentence-by-sentence verdicts as any other section.
- It never writes a sentence of the article, a page number or a verdict, and the evaluation does
  not use it. Every step is in the record and in the trace.

The same topic can give a different proposal another time. An exploration is recorded, not
reproducible; everything after your approval is.

### Drafting from several sources

An article can draw on more than one ready document (`docs/plans/PLAN_V7.md` §7). In the Write
view, add them under "Further sources for this article"; on the command line give `--document`
more than once:

```bash
python write_article.py --document thesis-<id> --document article-<id> --title "<t>" --outline outline.txt --coverage --dry-run
python write_article.py --document thesis-<id> --document article-<id> --title "<t>" --outline outline.txt
```

- **Coverage map.** Before drafting, see what each source holds for each section's question: pages
  and scores from the embedding step, no model. A score is a diagnostic, not a confidence.
- **Each section searches every source**, with a few passages at most from any one. In the view you
  can narrow a section to some of them.
- **Each sentence names its source** and carries notes of that source only; that is what the model
  is asked for. Every note says which source it is from, and the export lists notes under each
  source with its full reference.
- **Three things are raised for you to read, and decide nothing:** a sentence with notes from two
  sources, a sentence that names one author while its note is to another source, and wording that
  claims agreement ("scholars agree"). They are patterns; your verdict on each sentence is still
  the check.
- **Each source needs its own footnote map**, as a single source does, and an article reopens only
  against the sources it was drafted from.

**Not verified:** whether a model keeps sources apart when asked; no live draft has been made from
two sources. Published systems of this kind leave about one statement in seven cited but
unsupported (`docs/decisions/0013-several-sources.md`); nothing here is evidence this one does
better.

The steps are drawn in [`docs/workflows.md`](docs/workflows.md), generated from `workflows.py`
(`python scripts/workflow_diagrams.py`). The trace says what happened at each of them for one
article: what a section was asked, which pages it was shown, and why anything was blocked,
rejected or held back. The view shows the same trace in its Finish step.

`outline.txt` has one section per line, `Heading | the question the section must answer`, three to
six of them. `--from-record <record.json>` takes the title and outline from an earlier article
instead. `--dry-run` sends nothing: it prints the calls the plan would make and a ceiling on their
tokens, and a cost only if `LLM_PRICE_INPUT_PER_MTOK` and `LLM_PRICE_OUTPUT_PER_MTOK` are set.

Drafting spends API credit: one embedding call and one model call per section, one more model call
per section with `--editorial`, and one for each generated introduction, transition and conclusion.
Nothing is retried. It writes `output/articles/<id>/article.md` and `record.json`; `output/` is
ignored by git. **The record is saved after every step**, so a restart loses at most the step in
flight, and resuming does not send finished sections again. The verdicts on the notes are given in
the web view.

- **Every section goes through `ask.run_query`**, so facts come only from retrieved passages and are
  validated as any answer is. A section that fails validation, is refused, or contains a table is
  left out, and the reason is printed and recorded.
- **Footnotes and the reference list are never drafted from.** A footnote usually cites another
  writer, and the built-in index holds the thesis's footnotes as body text. `article/sources.py` cuts
  footnote text out of what the model sees, leaves out reference-list passages, and leaves out a
  passage that is mostly footnote. The index itself is never changed: the filter is a side file of
  passage ids and character offsets (`footnote_maps/`), with no text of the thesis in it. Every
  exclusion is counted and shown. It is a heuristic about the shape of a page, tested on one thesis.
- **Introduction, transitions and conclusion** are either your own words or drafted only from
  passages the sections already cite. Nothing new is retrieved. Generated ones, and the model's own
  inferences, open with the words "Commentary (the article's own reading, not the author's):". A
  generated sentence that carries no note is raised for you to check.
- **Notes are plain `[n]` markers** with a Sources list resolved from stored provenance, in a form
  Medium can import: no tables, no footnotes. A marker closes the clause it supports and is never a
  word of the sentence: a section that writes "[5] states…" or "according to [2]" is blocked.
  One passage per bracket: a joined marker such as "[E1, E2]" cannot be resolved to a page, so it
  fails validation, in an article and in an answer alike, and no raw handle is ever printed
  ([ADR 0006](docs/decisions/0006-one-handle-per-bracket.md)).
- **Quotation is limited.** A direct quotation is at most 25 words and quotations at most a fifth of
  a section; over either, the section is blocked.
- **Limits are gathered at the close**, under "What this article does not cover", at most one line
  per section and written for a reader. Everything else the model said about limits and gaps is in
  the record.
- **Commentary is off by default.** Switched on, a section prints at most one paragraph of the
  model's own reading, and each one needs your own verdict before the article can leave draft.
  A sentence that gives an act to a named person the cited passage does not show acting is raised
  for you to read.
- **The editorial pass is optional and off by default.** It asks for each section to be rewritten
  for flow, and keeps the rewrite only if every paragraph carries the notes it carried, no name,
  number or transliterated term is added, and there is no em dash. Otherwise the original stands
  and the reason is shown. The voice counts before and after are shown.
  You can show it the opening of your own published writing as an example of voice (a tick box in
  the view, `--voice-example FILE` on the command line). It is used for sentence length and joining
  only; a rewrite that borrows a name or a fact from it is rejected. The example is sent to the
  model ([ADR 0010](docs/decisions/0010-voice-example.md)).
- **Your verdicts.** Each note is judged *supports*, *partly* or *does not*. The article is marked
  DRAFT until every note has a verdict. A note judged *does not* keeps it a draft until its sentences
  are removed; the verdict stays in the record. The record gives the counts.
- **Voice** is reported as plain counts beside the same counts for your own writing (`--reference`).
  There is no score and no threshold: whether it is close enough is your call.

## Evaluation

Sprint E1 (`docs/plans/PLAN_V3.md`) adds the harness that measures what the demo could only show
anecdotally: how often the system answers, cites the right page, and refuses when it should.

**Results: pending the first recorded run.** No number appears in this section until it has been
measured, recorded in `runs/`, and rated. The question set is still being written by the researcher.

### Method

1. **Question set** — `evaluation/questions_v1.yaml`, 30 slots with a target of 15 ANSWERABLE,
   5 PARTIAL, 7 UNANSWERABLE and 3 ADVERSARIAL. Every question and every gold label is written by
   the researcher from knowledge of the thesis. Nothing in the set is generated by a model: a
   model-written test set would be graded by the thing it tests. Gold labels are **printed page
   labels**, the same labels the citation renderer resolves from stored provenance. The file holds
   no thesis text.
2. **Gold check** — `python scripts/check_gold.py` validates the file against
   `data/canonical/pages.jsonl` and prints a pass/fail table of ids, categories and page labels. It
   never prints the question, the notes, or any thesis text. A blank slot is reported as "not
   written yet", not as an error, and every failure says what to do about it. A label that is not
   printed on exactly one page is rejected: the
   roman labels i–vii are printed twice (front matter and appendix), and printed 43 and 44 do not
   exist in the extraction because PDF pages 66 and 67 carry no printed number.
3. **Run** — `python evaluate.py` sends every written question through `ask.run_query()`, the same
   single pipeline the CLI and the web UI use. It refuses to start when no question is written or
   the gold check fails. Each question produces one record in `runs/eval_<timestamp>.jsonl` with
   the model string, embedding model, prompt hash and top-k read from configuration, the retrieved
   page labels with their rank, the cited page labels, and every validation failure.
4. **Failures are outcomes** — a provider error or malformed model output is written down as that
   question's result. It is never retried, and it stays in every denominator.
5. **Automatic metrics** — written to `runs/eval_<timestamp>.md`, each as a count `n/N` over a
   stated population: refusal correctness, false refusal (case B), retrieval recall@k, rank of the
   first gold page, citation hit, contract violations by type, and partial discipline. None of them
   is called accuracy, and no retrieval similarity score is reported as a result.
6. **Human rating** — `evaluation/rating_sheet_v1.csv` gets one row per answered question with
   three blank columns: `supported`, `faithful_qualification`, `attribution`. Whether an answer is
   correct is the rater's verdict, never the harness's. A sheet that already holds a rating is
   never overwritten.

```bash
pip install -r requirements.txt -r requirements-dev.txt
python scripts/check_gold.py     # validate the question file; no API call
pytest                           # offline suite; no API key, no network
python evaluate.py               # live run; spends API credit on both providers
python scripts/results_tables.py runs/eval_<timestamp>.jsonl   # Markdown + LaTeX tables from a recorded run
```

The offline suite replaces the generation model at `ask.call_model` and the embedding provider with
a deterministic stand-in; retrieval ranking, validation, citation resolution and rendering run as
real code. The CI workflow from PLAN_V3 §7 runs the same suite on every push once it is added
under `.github/workflows/`; until then the suite is run locally. The live run is never in CI.

### Repeated runs and the no-retrieval baseline (Sprint E2)

`docs/plans/PLAN_V5.md` adds the two things a single grounded run cannot give: a comparison, and a
sense of how much one run varies from the next. **No results yet**: both need the question set.

```bash
python evaluate.py --repeat 3            # three runs under one run group; each metric per run, with min and max
python evaluate.py --baseline no-rag     # the same questions with retrieval switched off
```

- **The baseline changes one thing.** It is the same model and the same prompt file, byte for
  byte, with an empty evidence block, sent through the same `ask.run_query`. Because that prompt
  tells the model to answer only from evidence, most baseline answers are expected to be refusals;
  that is what this design measures, and it is not what the model would say if simply asked.
- **Page numbers the model writes are checked** against the thesis's printed page labels. A number
  the thesis does not print is counted as a fabricated citation. A number it does print is not
  thereby correct; that remains a human rating.
- **A baseline answer is an evaluation record only.** Every record, summary and rating sheet is
  labelled `baseline_no_rag`, it is never rendered as a cited answer, and no interface can ask for it.
- **Repeats report the spread, not an average.** With a handful of runs a mean would mislead.

### Limits

- **One document.** Results will describe this thesis and this index, not RAG in general.
- **About 30 questions.** Each count is small; a difference of one or two questions is not a finding.
- **One rater, who is also the author** of the thesis and the builder of the system. This is a
  disclosed bias, not a controlled one.
- **One run is a sample.** Generation is nondeterministic. E1 reports a single run; repeat runs and
  the RAG / no-RAG baseline are planned for E2.
- **Page-level gold.** A gold page counts as retrieved or cited when it lies in a passage's stored
  page range. That shows the right page was reached, not that the right sentence was used.

## Presentations

| File | Venue |
|---|---|
| [`docs/presentations/ITCC-2026-Source-Grounded-Research-Assistant.pptx`](docs/presentations/ITCC-2026-Source-Grounded-Research-Assistant.pptx) | 28th International Turkish Cooperative Congress (ITCC-2026), 14 August 2026 — 20-minute online session |
| [`docs/presentations/ITCC-2026-speaker-notes.md`](docs/presentations/ITCC-2026-speaker-notes.md) | The same speaker notes, exported as a run sheet with timings |

Sixteen slides covering the problem, the grounding and refusal design, the three demonstration
questions, the evaluator view, and current status. Three things to know before reusing it:

- The title and closing slides carry `[ Affiliation ]` and `[ email ]` placeholders.
- The interface screenshots come from the Streamlit web UI (`app.py`). The deck was committed on
  12 August 2026, the day before the corpus was changed (see the Task Log), so the screenshots
  show the earlier demonstration thesis, not the current one.
- Those screenshots were captured with the model call stubbed. Page numbers, citations, section
  titles and retrieval scores in them are real — read from the index — but the generated prose is
  representative rather than a recorded model output.

## Task Log

Chronological record of completed and approved work. Rows are appended after each sprint is
implemented and approved — existing rows are never removed or reordered.

| Date | Sprint | Task | Status | Files Touched |
|---|---|---|---|---|
| 2026-08-11 | — (Planning) | Produce architecture and Agile implementation plan for the source-grounded RAG prototype | Planning complete — awaiting human approval | `docs/plans/PLAN_V2.md`, `README.md`, `CLAUDE.md` |
| 2026-08-11 | — (Demo slice) | Build the minimum end-to-end vertical slice: PyMuPDF extraction with printed-page and running-header provenance, chapter/section-bounded chunking (~700 tokens, 15% overlap), `text-embedding-3-large` embeddings, brute-force cosine retrieval (k=5), grounded generation with opaque `[En]` handles resolved to page-numbered footnotes by the renderer, refusal path, and blocking post-generation validation. 320 pages → 249 chunks. | Implemented and committed to `main` (`9577d6e`) | `config.py`, `embeddings.py`, `ingest.py`, `ask.py`, `prompts/system_grounded_v1.md`, `index/`, `data/canonical/` |
| 2026-08-12 | — (Demo slice) | Add `main.py` interactive CLI wrapper. Refactored `ask.py`'s core into a shared `run_query()` returning a `QueryOutcome`, so the single-question and interactive entry points call one pipeline; cached the Anthropic client and system prompt, and load the index once per session. Clean exit on `exit`/`quit`/`q`, Ctrl+C and Ctrl+D. All three demo questions re-run through both entry points: retrieval diagnostics and sufficiency labels byte-identical, generated prose varies (model nondeterminism). | Implemented; committed to `main` (`91ad972`) | `main.py`, `ask.py`, `README.md` |
| 2026-08-12 | — (Demo slice) | Add `app.py`, a Streamlit web chat UI for the conference demo — the third shell over `ask.run_query()`, adding no retrieval, generation, citation or validation logic of its own. Index loaded once per process (`st.cache_resource`); conversation history in `st.session_state` only. Renders a sufficient answer as prose with a `Sources:` line and collapsible full citations, a refusal as a plain non-alarming notice, `[AI INTERPRETATION]` as a distinct labelled callout, and retrieval scores collapsed into "Technical details (for evaluators)" captioned as diagnostics rather than confidence. Provider/auth/network errors and validation failures are reported in plain language, never as a traceback. Verified: the real index loads and the provider-failure path renders correctly; the three demo questions were exercised through the real provenance, citation and validation code with the model call stubbed — **the live end-to-end run against the API is still outstanding and must be done before the demo**. | Implemented; pushed to `claude/streamlit-web-ui-eyheeg` (`3d5b62f`) — awaiting review | `app.py`, `README.md` |
| 2026-08-13 | — (Corpus swap) | Replace the Sönmez corpus with Karimov (2017), *The Qur’anic Concept of Justice (al-ʿAdl) from a Nursian Perspective* (Durham, 288 pp). Lifted the layout constants measured from one PDF out of `ingest.py` into a layout profile in `config.py`, added `chapter_source` (running header or chapter heading) and chapter runs built from page slices so hard rule 8 holds by construction, and excluded reference apparatus from evidence via `excluded_chapter_prefixes`. Fixed three latent extraction defects found by calibrating against a second document: the caption filter swallowed `"Table of contents"`, heading-merge fused a chapter title with the section beneath it, and pages with text but no body text were indistinguishable from blank pages. Swapping to the new thesis was then configuration only — no pipeline code changed. 288 pages → 266 chunks. Provenance audited against the PDF itself: 266/266 chunks carry the page label actually printed on their pages, and every word of every chunk appears on the pages it claims. All three entry points re-verified live against the API, including the refusal path. A second calibrated corpus (Leung 2019) is kept on `feature/swap-corpus-leung` as a fallback. | Implemented and approved; on `feature/swap-corpus-karimov` (`5468662`) — deliberately **not** merged, under test on the branch | `config.py`, `ingest.py`, `README.md`, `docs/decisions/0001-corpus-swap-via-layout-profile.md`, `data/`, `index/` |
| 2026-08-12 | — (Deployment) | Containerise the web UI for continuous self-hosting on a Raspberry Pi: `python:3.11-slim` image running as an unprivileged user, runtime dependencies pinned in `requirements.txt` (ingestion dependencies deliberately excluded — the committed index means a deployed container never re-ingests), Streamlit health endpoint wired to a Docker `HEALTHCHECK`, `restart: unless-stopped`, and capped json-file logging so an SD card cannot fill. Credentials are read at run time from a host `.env` and never enter an image layer; `data/` is excluded from the build context so the source PDF is not baked in. Published to loopback by default, since the app has no authentication and every question spends API credit. **Not build-tested — no Docker daemon was available in the authoring environment; verification is `docker compose up -d --build` on the target Pi.** | Implemented; pushed to `claude/docker-deploy` — awaiting review | `Dockerfile`, `compose.yaml`, `.dockerignore`, `.env.example`, `requirements.txt`, `docs/deployment/raspberry-pi.md`, `README.md` |
| 2026-08-14 | — (Corpus swap) | Index the bibliography as tagged apparatus instead of excluding it, reversing decision 4 of ADR 0001. That exclusion rested on an unmeasured claim — that a reference list would displace substantive evidence — and measurement disproved it: bibliography chunks took 0 of 50 evidence slots across 10 substantive questions, because dense embeddings encode a reference list as *"a list of references"* rather than as its subject matter, while on questions about the thesis's sources they ranked #1–#2. `apparatus_chapter_prefixes` replaces `excluded_chapter_prefixes`; every chunk now carries `kind` `source` or `apparatus`, and the tag is carried to both audiences — to the model in the evidence block header, and to the reader in the citation and the web UI `Sources:` line. `prompts/system_grounded_v2.md` adds a *Reference apparatus* section (apparatus supports only what the thesis cites; a title is never evidence of its contents; apparatus alone never establishes the author's position); `v1` is untouched so earlier runs stay reproducible. Index grows 266 → 294 chunks (28 apparatus, ~18,500 tokens). Title-as-content fabrication verified as guarded: asked what the thesis concludes about Hizb ut-Tahrir — present only as a bibliography title — the system refuses and reasons that the apparatus passage "could only establish what the thesis cites, not its conclusions". **Caveat: the measurement is dense-retrieval only.** Under the hybrid dense + BM25 retrieval specified in `PLAN_V2` §8–10 a bibliography chunk is a keyword magnet, so the 0% displacement result must be re-measured when hybrid lands. | Implemented and approved; on `feature/swap-corpus-karimov` (`3c6dbc9`) — open as PR #2 | `config.py`, `ingest.py`, `ask.py`, `app.py`, `prompts/system_grounded_v2.md`, `README.md`, `docs/decisions/0002-bibliography-as-tagged-apparatus.md`, `index/` |
| 2026-11-14 | E1 (Evaluation harness) | Build the evaluation harness from `docs/plans/PLAN_V3.md` §3–§7. `scripts/check_gold.py` validates the gold question file against the printed page labels in `data/canonical/pages.jsonl`: a gold page must be a quoted label printed on exactly one page, so the roman labels i–vii (printed in both the front matter and the appendix) and printed 43/44 (PDF pages 66–67 carry no number) are rejected; every failure says what to do, a blank slot is "not written yet", and the table never prints question or thesis text. `evaluate.py` sends each written question through `ask.run_query()` — no second pipeline — and writes `runs/eval_<timestamp>.jsonl`, a Markdown summary and `evaluation/rating_sheet_v1.csv`; it refuses to start with no written question, a failed gold check or a rating sheet that already holds ratings, records provider errors and malformed output as outcomes that stay in every denominator, never retries, and records the model, embedding model, prompt hash and top-k from configuration. `evaluation/metrics.py` reports the PLAN_V3 §5 metrics as `n/N`, with "retrieval not measured" as its own count; nothing is called accuracy and no similarity score is reported. Offline suite of 127 tests (126 passing, 1 strict `xfail` documenting that `ask.PAGE_CLAIM_RE` misses the word "page"), with the generation model replaced only at `ask.call_model` and the embedding provider by a deterministic stand-in; each test was shown red under at least one of 120 deliberate breaks. `ask.py` unchanged. **Not yet done: the 30 questions are unwritten (researcher only), no live run has been made, so there are no results; the CI workflow (`.github/workflows/ci.yml`) is still to be added by a maintainer.** | Implemented and approved; merged to `main` in PR #6 (`6dcef35`) | `evaluate.py`, `evaluation/`, `scripts/check_gold.py`, `tests/`, `config.py`, `requirements-dev.txt`, `pytest.ini`, `.dockerignore`, `.gitignore`, `README.md` |
| 2026-08-12 | — (Dissemination) | Prepare the 20-minute ITCC-2026 conference deck: 16 slides in English covering the hallucination and audit-trail problem, relevance to cooperative governance, the grounding pipeline, the opaque-handle mechanism that makes a fabricated page reference structurally impossible, the three outcome types, the three demonstration questions as UI screenshots, the evaluator view, and current status including what is not yet done. Speaker notes with per-slide timings on every slide, plus anticipated questions; notes also exported as a standalone run sheet. Screenshots captured from the web UI with the model call stubbed — provenance, citations and retrieval diagnostics in them are read from the real index. | Committed to `claude/itcc-2026-deck` | `docs/presentations/ITCC-2026-Source-Grounded-Research-Assistant.pptx`, `docs/presentations/ITCC-2026-speaker-notes.md`, `README.md` |
| 2026-11-15 | — (Citation fix) | Correct the citation wording for a passage that runs onto a page with no printed number. `ask.page_phrase` named the passage's first PDF page as unprinted even when that page carried a number; it now names the pages recorded in the passage's own `pages_unresolved` and keeps the one label it has (`p. 42 and PDF p. 67, which has no printed number [VERIFY]`). No label is computed (hard rule 2). The evaluation record follows the renderer, so a partly numbered citation now carries its label. 11 tests written first and failing on the old code. | Implemented and approved; merged to `main` in PR #10 | `ask.py`, `evaluate.py`, `tests/test_citations.py` |
| 2026-11-15 | E2 (Repeats and baseline) | Implement `docs/plans/PLAN_V5.md`. `evaluate.py --baseline no-rag` asks the same questions with retrieval switched off: the identical prompt and model with an empty evidence block, through the same `ask.run_query` (`retrieve_evidence=False`), so the two conditions differ in one variable. Baseline records, summaries and rating sheets are labelled `baseline_no_rag`; a baseline outcome refuses to be rendered as a cited answer and no interface exposes the switch. Page numbers the model writes are checked against the printed labels; one the thesis does not print is counted as a fabricated citation. `--repeat N` runs the set N times under one run group and reports each metric per run with its minimum and maximum, with no average. `scripts/results_tables.py` writes Markdown and LaTeX tables from recorded runs, as `n/N`, labelling baseline runs and showing `n/a` where a metric does not apply. All tests offline and written first. **No results yet: the question set is still unwritten and no live run has been made.** | Implemented and approved; merged to `main` in PRs #11, #13 and #14 | `ask.py`, `evaluate.py`, `evaluation/metrics.py`, `scripts/results_tables.py`, `tests/`, `docs/plans/PLAN_V5.md`, `README.md` |
| 2026-11-15 | W0–W2 (Article writer) | Implement `docs/plans/PLAN_V6.md`. `article/topics.py` lists what a thesis covers from its printed structure, with no model. `article/sources.py` builds the filtered view an article drafts from: reference-list passages left out, footnote text cut from what the model sees, a passage that is mostly footnote left out; the filter is a side file of passage ids and character offsets with no thesis text (`footnote_maps/`), tied to the index by its corpus hash, and the index is never changed. Sections go through `ask.run_query`; introduction, transitions and conclusion through `ask.draft_from_evidence`, the same model call and validation on passages the sections already cite. `article/assemble.py` lays validated sections out as Markdown with plain `[n]` notes and a Sources list from stored provenance; a section that fails validation, is refused or holds a table is blocked with its reason. `article/pipeline.py` holds the draft, the researcher's verdict on each note (*supports* / *partly* / *does not*), the record, saving and reopening. The web app gains a "Write an article" view. All tests offline and shown red under deliberate breaks. **No live draft had been run when this was merged.** | Implemented and approved; merged to `main` in PR #19 (with #17 and #18) | `article/`, `footnote_maps/`, `scripts/article_trial.py`, `ask.py`, `app.py`, `tests/`, `compose.yaml`, `Dockerfile`, `docs/plans/PLAN_V6.md`, `README.md` |
| 2026-11-15 | — (Article quality) | Seven changes after the first real draft read badly as an article, with the research behind them in `docs/decisions/0005-article-quality.md`. (1) A note marker closes its clause and is never a word of the sentence; "[5] states" blocks the section. The article path sends a hashed prompt of rules of form through a new `instructions` argument on the one pipeline; questions and evaluation runs never pass it and are sent exactly as before. (2) Limits are gathered into one closing list, one reader-facing line per section at most; all of them stay in the record. (3) Commentary is off by default, one paragraph per section at most, and needs the researcher's own verdict; a pattern check raises sentences that give an act to someone the cited passage does not show acting. (4) A direct quotation is at most 25 words and quotation at most a fifth of a section. (5) An optional editorial pass rewrites a section for flow and is kept only if each paragraph carries the same notes, no name, number or transliterated term is added and there is no em dash; otherwise the original stands. (6) The record is saved after every step and an unfinished article is resumed without sending finished sections again. (7) `write_article.py` is a command-line shell over the same pipeline, with a dry run that never assumes a price. All tests offline, each change shown red under named deliberate breaks. **Not verified: no live draft has been made with these changes.** | Implemented; awaiting approval | `article/`, `prompts/article_section_v1.md`, `prompts/article_editorial_v1.md`, `ask.py`, `app.py`, `write_article.py`, `config.py`, `.env.example`, `tests/`, `docs/decisions/0005-article-quality.md`, `docs/plans/PLAN_V6.md`, `README.md` |
| 2026-11-15 | — (Handle fix) | Fix a grounding bug found in the first two real drafts: the model joined two passages in one bracket ("[E1, E2]"), the handle pattern did not match it, `citations_used` listed the parts, so validation passed and the bracket was printed raw on a sentence with no resolved note. A bracket that opens like a handle and is not exactly one `[En]` is now a `malformed_handle` validation failure, in answers and in articles; it is never split or repaired. The renderers add a last guard: any bracket that still looks like a handle, joined or unknown, is shown as `[unresolved note]`, and an article re-runs the check on reopening, so drafts recorded before the fix are blocked, not printed. The handle format is stated in new prompt versions (`system_grounded_v3.md`, `article_section_v2.md`, `article_editorial_v2.md`); earlier versions are kept. Em dashes in a section's prose are reported per section and left as written. Decisions in `docs/decisions/0006-one-handle-per-bracket.md`. Tests written first: 28 failed on the unchanged code. **Not verified: no live call; the question prompt, which the evaluation also uses, changed before any evaluation run was recorded.** | Implemented; awaiting approval | `ask.py`, `config.py`, `article/`, `app.py`, `write_article.py`, `prompts/`, `tests/`, `docs/decisions/0006-one-handle-per-bracket.md`, `README.md` |
| 2026-11-15 | — (UI: steps, navigation, copy) | Make the app easier to use after the researcher reported that Copy did not copy, switching view meant scrolling to the top, and the article page was heavy. Copy was a box of text whose copy icon needs the browser clipboard API, which is absent on plain http; a **Copy the answer** / **Copy the article** button now copies in one tap, with a fallback that works on plain http, a "Copied" label and a status announcement, and a copied answer carries its question, limits and sources. The three views sit in one slim bar pinned to the top. "Write an article" is five steps, one on screen at a time (Outline, Frame and options, Draft, Review, Finish), with Back keeping what was typed; review shows one note at a time and saves each verdict as it is given. Research and decisions in `docs/decisions/0007-steps-navigation-copy.md`. Walked in a browser at laptop, phone and dark-phone sizes and audited with axe-core; all tests offline. **Not verified: a real phone, Safari, a screen reader.** | Implemented; awaiting approval | `app.py`, `tests/test_article_app.py`, `tests/test_app.py`, `docs/decisions/0007-steps-navigation-copy.md`, `README.md` |
| 2026-11-15 | — (Checkable articles) | Make a drafted article checkable sentence by sentence and publishable as recorded, after the author's check of the first published article found six errors that every automatic check had passed. Research in `docs/decisions/0008-checkable-articles.md`. (1) Every sentence of section prose carries its own note; one without is held back until the researcher deletes it or keeps it as their own words. (2) The verdict is given per sentence and note, beside the one to three passage sentences that share most of its words; a per-note verdict from an earlier record is carried over and marked. (3) A claim the passage gives to a named person is flagged when the sentence drops the name; it raises and never blocks. (4) A sentence is edited or deleted in the view; the record keeps both wordings and an edit needs a fresh verdict. (5) Export is locked until the article is reviewed, and opens with the AI disclosure, names the source and lists compact sources (`OWNER_NAME`). (6) An introduction or conclusion is a suggestion from the article's own text, printed without a label once the researcher uses it. (7) A retrieval preview shows pages and scores per brief from the embedding step alone (`PREVIEW_MIN_SCORE`). (8) Outline briefs by rhetorical move, from the thesis's own titles, with no model. It remains a workflow: no loop, no retry, no automatic verdict. All tests offline, each change shown red under named deliberate breaks. **Not verified: no live model call; Medium's rules in Medium's own words; a retrieval threshold for the real embedding model.** | Implemented; awaiting approval | `article/`, `ask.py`, `app.py`, `write_article.py`, `config.py`, `.env.example`, `prompts/article_frame_v1.md`, `tests/`, `docs/decisions/0008-checkable-articles.md`, `docs/plans/PLAN_V6.md`, `README.md` |
| 2026-11-16 | — (Term table) | List the terms an article uses in more than one section, each with every sentence that uses it, in the review. One term named two different things in two sections of the first published article; each sentence matched its own passage, so no check and no per-sentence verdict could show it. A term is a transliterated word, a quoted phrase or a recurring run of two or three content words. No model; it decides nothing, blocks nothing and is recorded by sentence id. `docs/decisions/0009-terms-across-sections.md`. | Implemented; awaiting approval | `article/terms.py`, `article/pipeline.py`, `app.py`, `tests/`, `docs/decisions/0009-terms-across-sections.md`, `README.md` |
| 2026-11-16 | — (Voice example) | Show the editorial pass the opening of the researcher's own published prose (about 300 words) as an example of voice, when the researcher asks for it. The editorial prompt (`article_editorial_v3.md`) takes sentence length and joining from it and nothing else; a rewrite is still checked against the draft alone, so a name, number or first person borrowed from the example is rejected and the original stands. Off unless asked for (`--voice-example`, a tick box in the view). The example is kept with the plan so a resumed draft has it, and is sent to the model provider. `docs/decisions/0010-voice-example.md`. **Not verified: whether it moves the voice counts; no live call.** | Implemented; awaiting approval | `prompts/article_editorial_v3.md`, `article/pipeline.py`, `article/checks.py`, `app.py`, `write_article.py`, `tests/`, `docs/decisions/0010-voice-example.md`, `README.md` |
| 2026-11-16 | — (Housekeeping) | Remove `scripts/article_trial.py`, the Sprint W0 trial script, now that `write_article.py` is the command line for articles; its tests drive `write_article.py` instead, which now also prints the source filter's counts and says when no reference writing was given. Bring the WHAT section of `CLAUDE.md` up to date: it still said no source code existed and described a planned package layout. It now lists what is built, and says that hybrid retrieval and a SQLite index are planned, not built. No behaviour of the app changes. | Implemented; awaiting approval | `scripts/article_trial.py` (removed), `write_article.py`, `tests/test_article.py`, `CLAUDE.md`, `README.md` |
| 2026-11-16 | — (Second opinion) | Let the researcher ask the model, once per sentence-and-note pair, whether the cited passage supports the sentence, and only after giving their own verdict on it. The answer (supports, partly, does not, with a reason) is shown as the model's reading and recorded apart from the verdict. It changes no verdict and counts for nothing in the support figures, the article's status or what blocks export; where it differs from the researcher's verdict the view says so. One call on the one cited passage, nothing retrieved, through the same model call and validation (`prompts/article_support_v1.md`). No "check everything" button. `docs/decisions/0011-second-opinion.md`. **Not verified: no live call; whether its readings are any good on this thesis.** | Implemented; awaiting approval | `prompts/article_support_v1.md`, `article/pipeline.py`, `article/checks.py`, `app.py`, `tests/`, `docs/decisions/0011-second-opinion.md`, `README.md` |
| 2026-11-16 | — (Diagram and trace) | Write the three workflows down once as data (`workflows.py`: asking a question, drafting an article, running the evaluation) and generate `docs/workflows.md` from it as Mermaid diagrams; each step states whether a researcher, a model call, an embedding call or plain code carries it out. Add a trace of one article (`article/trace.py`): what went into each step, what came back, and why anything was blocked, rejected or held back, shown in the Finish step and by `write_article.py --trace <id>`, with no call and no passage text. No graph framework is adopted, and nothing here runs the pipeline; reasons in `docs/decisions/0012-workflow-diagram-and-trace.md`. Tests fail if a step names a missing function, the committed diagram is stale, a workflow gains a loop, or a model call is followed by a branch. **Not verified: the diagrams as GitHub draws them; the trace on a phone.** | Implemented; awaiting approval | `workflows.py`, `scripts/workflow_diagrams.py`, `docs/workflows.md`, `article/trace.py`, `write_article.py`, `app.py`, `tests/test_workflows.py`, `tests/test_article_app.py`, `docs/decisions/0012-workflow-diagram-and-trace.md`, `README.md` |
| 2026-11-17 | M0 (Several sources: plan) | Write `docs/plans/PLAN_V7.md` and `docs/decisions/0013-several-sources.md` after the researcher asked for journal-article ingestion and articles that cite several sources. Decided with the researcher: journal articles and book chapters with a text layer beside theses, no OCR; a fixed workflow with a coverage map, not an agent. Four sprints follow, each approved separately: article ingestion (M1), collection retrieval on the one pipeline (M2), the article writer over several sources with three new checks (M3), Ask across sources (M4, optional). Documents only; no code. | Plan written; M1–M4 awaiting approval | `docs/plans/PLAN_V7.md`, `docs/decisions/0013-several-sources.md`, `README.md` |
| 2026-11-17 | M0 (Amendment: exploring agent) | Append §14 to `docs/plans/PLAN_V7.md` and write `docs/decisions/0014-exploring-agent.md` after the researcher asked for an agent designed from the tools research institutions use, and chose its scope: explore and propose. One agent, three tools that are plain code, a step cap and cost ceiling held by code, a proposal (theme, outline, passages per section) that the researcher edits and approves before anything is drafted, sections drafted only from approved passages by the existing call and validation, every step recorded. It never writes article prose, a page number or a verdict, and the evaluation does not use it. Sprint A1; documents only, no code. | Plan written; A1 awaiting approval | `docs/plans/PLAN_V7.md`, `docs/decisions/0014-exploring-agent.md`, `README.md` |
| 2026-11-17 | A1 (Exploring agent) | Build the exploring agent of `PLAN_V7.md` §14. `article/explorer.py`: a plain loop in which the model chooses its own searches over the filtered source, with three tools that are code (list the sources, search, propose), a cap on model calls and on searches (`EXPLORER_MAX_STEPS`), a token ceiling counted and shown before anything is sent, and a check that every passage a proposal names was returned by a search in that run. One new model boundary, `ask.call_explorer`; a provider without tool use is refused in plain words. `pipeline.approve` records the researcher's approval and what they changed; an approved section is drafted only from its approved passages through `ask.draft_from_evidence`, with nothing retrieved. The Write view gains an optional explore area and proposal view, `write_article.py` gains `--explore`, `--explore-repeat` and `--from-exploration`, the trace and `docs/workflows.md` gain the step (a new kind, "agent, bounded"), and the article record (schema 5; 2 to 4 still open) holds the whole exploration without passage text. The agent writes no prose, page number or verdict and the evaluation cannot reach it. `CLAUDE.md` now names the second model boundary. 29 named deliberate breaks each turn a test red. **Not verified: no live exploration has been run, so tool use with the configured model, the quality of proposals and whether the agent finds more than a ranked list are all unknown; adding a passage of the researcher's own choosing in the view waits for the coverage map (M3).** | Implemented; awaiting approval | `article/explorer.py`, `prompts/explorer_v1.md`, `ask.py`, `config.py`, `.env.example`, `article/pipeline.py`, `article/assemble.py`, `article/trace.py`, `workflows.py`, `docs/workflows.md`, `app.py`, `write_article.py`, `tests/`, `CLAUDE.md`, `docs/decisions/0014-exploring-agent.md`, `README.md` |
| 2026-11-17 | M1 (Article ingestion) | Let the library take journal articles and book chapters (`PLAN_V7.md` §5). A document now has a kind, thesis or article. `layout.py` measures whether body text is set in one or two columns and where two divide; `ingest.py` reads a two-column page down the left column and then the right, with a block across both columns dividing the page; a footnote is looked for at the foot of its own column, in the measurement and in the article writer's footnote map. In a document that prints no chapters, a section headed "References" is indexed as reference apparatus. An article's title, authors, year and DOI are proposed from its first page and confirmed by the researcher, who may add the journal, volume and pages; nothing is looked up. The audit lists pages whose reading order could not be established and does not block on them. The built-in thesis is measured and extracted exactly as before. Rules and cut-offs in `docs/decisions/0015-article-ingestion.md`. 23 named deliberate breaks each turn a test red. **Not verified: no real article has been ingested; the rules were calibrated on synthetic two-column PDFs, and the audit cannot detect columns read in the wrong order.** | Implemented; awaiting approval | `documents.py`, `layout.py`, `ingest.py`, `identity.py`, `upload.py`, `audit.py`, `article/footnotes.py`, `app.py`, `tests/`, `docs/decisions/0015-article-ingestion.md`, `README.md` |
| 2026-11-17 | M2 (Several sources, one question) | Ask a question of several documents at once, on the one pipeline (`PLAN_V7.md` §6). `ask.retrieve_collection` embeds the question once, ranks each source's index with the existing cosine code, keeps at most `PER_SOURCE_PASSAGES` (3) from each, and merges by score; it refuses indexes built with different embedding models. `ask.run_query(collection=...)` uses it and sends one hashed instruction, `prompts/collection_v1.md`, through the existing `instructions` argument: attribute each claim to its passage's author by name, keep sources apart, claim no agreement the passages do not show. The system prompt is not changed. Each note names its own source; the run record lists the source of every passage and is re-read under each one's identity. `ask.py --document` may be given more than once. A question of one document is sent and recorded exactly as before, held by a test, and `evaluate.py` is not touched. 17 named deliberate breaks each turn a test red. **Not verified: no live call; whether a model follows the collection instruction; scores from different documents are merged as if comparable.** | Implemented; awaiting approval | `ask.py`, `runs.py`, `config.py`, `.env.example`, `prompts/collection_v1.md`, `tests/test_collection.py`, `tests/test_article.py`, `README.md` |
| 2026-11-17 | M3 (Article writer, several sources) | Draft an article from several documents (`PLAN_V7.md` §7). A workspace holds its sources in order, each with its own filtered passages and footnote map. A section of such an article goes through `run_query(collection=...)` under `prompts/collection_v1.md` and a several-sources version of the rules of form, `prompts/article_section_v3.md` (one source a sentence); an article of one source is sent exactly as before. `pipeline.coverage` is the coverage map: the question embedded once, each source's best passages by page and score, no model. A section may be narrowed to some sources in the view. Three checks raise a sentence for the researcher and decide nothing: notes from two sources, an author named whose source is not the one cited, wording that claims agreement. The article, its notes, the export (notes grouped under each source's full reference) and the disclosure name every source. The exploring agent searches every source or one by id, and the researcher can add passages to a proposal from the coverage map. The record lists every source and its index hash and stays at schema 5; an article reopens only against its own sources. `write_article.py --document` may be repeated, with `--coverage`. 29 named deliberate breaks each turn a test red; checked in a browser at laptop and phone widths. **Not verified: no live draft from two sources; whether a model keeps sources apart; the three checks are patterns and miss a wrong-source claim that names nobody.** | Implemented; awaiting approval | `article/pipeline.py`, `article/checks.py`, `article/assemble.py`, `article/export.py`, `article/explorer.py`, `article/trace.py`, `prompts/article_section_v3.md`, `app.py`, `write_article.py`, `workflows.py`, `docs/workflows.md`, `tests/`, `docs/decisions/0013-several-sources.md`, `README.md` |
| 2026-11-17 | M4 (Ask across sources) | The Ask view offers "Ask all N ready sources at once" when more than one document is ready (`PLAN_V7.md` §8). A ticked question goes through `run_query(collection=...)` over every ready source, is recorded with its sources and the source of each passage, and has its own conversation and history, rebuilt from disk with each note under its own source. Unticked, and whenever only one document is ready, the view asks the active document exactly as before. Five named deliberate breaks each turn a test red. **Not verified: no live call; not checked on a phone.** | Implemented; awaiting approval | `app.py`, `tests/test_article_app.py`, `README.md` |
| 2026-11-18 | M1 (Real-article trial) | Run the article ingestion of `PLAN_V7.md` §5 on three real open-access articles (a conference paper and two journal articles; measurement, extraction and audit, no model or embedding call, no article text kept). Reading order was right on every page read against its PDF. Six defects were found and fixed, each now held by a test on a synthetic PDF that reproduces it: lines of body text a hair smaller than the rest were dropped (about 3% of one article); furniture that differs between left- and right-hand pages was not recognised, so a running head became a chapter; a page number inside a journal's footer line was not read; a form appended with its own numbering would have been cited as pages of the article; a repository's stamp printed up the margin was proposed as the title and read as a heading; and the proposed year was a cited work's. An article's top-level heading is now cited as a section. The built-in thesis is extracted byte for byte as before. Recorded in `docs/decisions/0015-article-ingestion.md`, with what remains wrong: subscripts dropped inside sentences, the title block as one heading, fragments from figures and tables. 14 named deliberate breaks each turn a test red. **Not verified: no live model call (no API key in the test environment); no humanities article with long footnotes; three articles are few.** | Implemented; awaiting approval | `layout.py`, `ingest.py`, `audit.py`, `identity.py`, `ask.py`, `documents.py`, `tests/pdf_factory.py`, `tests/test_article_ingestion.py`, `tests/test_layout.py`, `docs/decisions/0015-article-ingestion.md`, `README.md` |
| 2026-12-27 | — (Gaps are checked) | Check `unsupported_by_evidence` like the rest of an answer, after an architecture review found that it was printed without being validated or scrubbed, so a raw handle or an invented page number in it reached the reader on an answer reported as grounded. It is now scrubbed on the command line, on the page and in the copied answer, and checked by `ask.validate`, so the evaluation counts a violation there; a handle in it grounds nothing. The 22 answers recorded so far, 10 of them from the evaluation run of 25 December 2026, were validated again and no result changed. Three smaller fixes: a model refusal no longer ends the `main.py` session; a thesis removed and added again with a corrected author is cited under that author in "Ask all ready sources" and the article writer; key-shaped text in an error is redacted from the web UI's run log, by the rule `evaluate.py` already used. Recorded in `docs/decisions/0016-gaps-are-checked.md`. Tests written first and failing on the old code. **Not done: article records and the upload log still store error text without redaction; "page 12" is still not recognised as a page number. No live model call.** | Implemented and approved; PR #54 | `ask.py`, `app.py`, `main.py`, `runs.py`, `evaluate.py`, `tests/`, `docs/decisions/0016-gaps-are-checked.md`, `README.md` |
| 2026-12-27 | — (One run record) | Record every question asked from a shell, failures included, in the one run log. Before, only the web UI wrote to it: a question asked with `ask.py` or `main.py` left no trace, and `ask.py --json` printed a second shape. `runs.record` now builds, redacts and writes the record, marked with the shell that asked, and `--json` prints the record that was logged. A question that fails in `ask.py` prints one line and exits with 1. The web UI shows command-line questions, labelled; it shows every question of several sources in one conversation that names the sources searched, which used to vanish when another document became ready; and a reopened answer names the model that gave it. `ask.run_query` still records nothing, so the evaluation and the article writer keep their own records and formats. Errors in article and upload records are redacted by the same rule. Decided with the researcher question by question; recorded in `docs/decisions/0017-one-run-record.md`, with a first `GLOSSARY.md`. The 12 existing records reopen with their citations. Tests written first and failing on the old code. **Not done: a failed question keeps no passages; one cancelled with Ctrl+C is not recorded. No live model call.** | Implemented and approved; PR #55 | `runs.py`, `ask.py`, `main.py`, `app.py`, `upload.py`, `article/pipeline.py`, `article/explorer.py`, `workflows.py`, `docs/workflows.md`, `docs/decisions/0017-one-run-record.md`, `GLOSSARY.md`, `tests/`, `README.md` |
| 2026-12-27 | — (Failed questions) | Let a question that fails keep the passages it had found. When the model failed they were lost with the exception: the evaluation recorded retrieval as not measured although it had been done, and the run log recorded no evidence. `ask.run_query` now raises `QuestionFailed`, which carries the stage that failed, the passages and the original error. A question that fails after retrieval, by a provider error, a refusal by the provider or output that cannot be read, counts towards recall; only one whose retrieval itself failed is not measured. The run log keeps the passages and names the stage in `failed_at`. Nothing is retried. Recall can therefore be higher than under the old rule in a run with failed questions; the one recorded run, of 25 December 2026, had none, so its numbers stand. Recorded in `docs/decisions/0018-a-failed-question-keeps-its-passages.md`. Tests written first and failing on the old code. **Not done: the web UI shows a failed question's error and not its passages; the article writer's own records of a failed section are unchanged. No live model call.** | Implemented and approved; PR #56 | `ask.py`, `evaluate.py`, `runs.py`, `tests/`, `docs/decisions/0017-one-run-record.md`, `docs/decisions/0018-a-failed-question-keeps-its-passages.md`, `README.md` |
| 2026-12-27 | — (Model picker) | Choose the generation model per question in the Ask view. With `LLM_MODEL_CHOICES` set, the page offers a picker with `LLM_MODEL` first as the default; without it the page is unchanged. The choice lasts for the open tab and travels with the question as an argument to `ask.run_query`, because the settings are shared by every tab. The run record names the model that was asked, for a failed question too, and the page names it under every answer. A model that fails is recorded as failed and no other is tried. Articles, the command line and the evaluation keep to the configured model. Decided with the researcher question by question; recorded in `docs/decisions/0019-choosing-the-model-per-question.md`. Tests written first and failing on the old code. **Not verified before merging: how the picker looks in a browser or on a phone.** | Implemented and approved; PR #58 | `app.py`, `ask.py`, `config.py`, `runs.py`, `.env.example`, `tests/`, `docs/decisions/0019-choosing-the-model-per-question.md`, `README.md` |
| 2026-12-27 | — (Answer contract) | Give the answer contract one owner, `answer.py`: the schema and its check, the fields a reader sees, the handle and page-number rules, validation and the refusal test, used by the pipeline, the shells, the evaluation and the article writer. The field list had been written out in eight places, and only the evaluation checked an answer's shape, so an empty payload passed validation as grounded and then crashed the page. An answer with the wrong shape is now a failed question whose record keeps what the model returned; a reopened answer is checked for shape only and its recorded verdict stands; "page 12" is an invented page number everywhere, as "p. 12" was, which closes a gap known since Sprint E1. The page, the copied text, the command line and the evaluation lay out one reading of an answer. The 22 recorded answers were validated again with no result changed, and are shown identically. Tests of the page no longer depend on the models listed in `.env`. Decided with the researcher question by question; recorded in `docs/decisions/0020-one-owner-for-the-answer.md`. Tests for the changed rules written first and failing on the old code. **Not done: a blocked article section records the reason and not the raw answer; model text that is not JSON is recorded as an error without the text. No live model call.** | Implemented and approved; PR #59 | `answer.py`, `ask.py`, `app.py`, `evaluate.py`, `runs.py`, `article/assemble.py`, `article/checks.py`, `tests/`, `CLAUDE.md`, `GLOSSARY.md`, `docs/decisions/0020-one-owner-for-the-answer.md`, `README.md` |

## Companion: Work Brain template

[`work-brain/`](work-brain/) is a separate, self-contained template that applies the same
grounding ideas to personal working notes: an Andrej Karpathy-style LLM knowledge base for
Claude Code. Notes in `raw/` are compiled into a linked `wiki/` (read in Obsidian). A
pre-compile guard blocks credentials and financial identifiers, and `/query` refuses when the
wiki does not cover a question. It is stdlib-only Python and does not depend on the RAG code.
See [`work-brain/README.md`](work-brain/README.md).
