"""The run record — `runs.py`: what is written for a question, and what is read back."""

from __future__ import annotations

import dataclasses
import json

import pytest

import ask
import runs

MANIFEST = {"document_id": "fixture-document", "embedding_model": "fixture-embedding", "corpus_text_sha256": "hash"}
OTHER = {**MANIFEST, "document_id": "other-document"}


@pytest.fixture
def outcome(items, answer):
    return ask.QueryOutcome("FIXTURE?", answer(), items[:2], [], "fixturehash")


def stored() -> list[dict]:
    return [json.loads(line) for line in runs.settings.runs_path.read_text(encoding="utf-8").splitlines()]


def keep(question, manifests=(MANIFEST,), shell=runs.ASK, **kwargs) -> dict:
    return runs.record(question=question, manifests=list(manifests), shell=shell, **kwargs)


@pytest.mark.parametrize("shell", [runs.WEB, runs.ASK, runs.MAIN])
def test_a_record_says_which_shell_asked_and_is_returned_as_it_was_written(outcome, shell):
    record = keep("FIXTURE?", shell=shell, outcome=outcome)

    assert stored() == [record]
    assert record["asked_from"] == shell and runs.asked_from(record) == shell
    assert record["result"] == outcome.result and record["document_id"] == "fixture-document"


def test_a_record_from_before_shells_were_named_was_asked_in_the_web_ui():
    assert runs.asked_from({"question": "FIXTURE?"}) == runs.WEB


def test_a_failed_question_is_recorded_with_its_error_and_nothing_key_shaped():
    """The log is kept, and can be downloaded from the page (hard rule 3)."""
    secret = "sk-" + "F" * 24
    record = keep("FIXTURE?", error=RuntimeError(f"FIXTURE auth failed for {secret}\nsecond line"))

    assert stored() == [record]
    assert record["error"] == "RuntimeError: FIXTURE auth failed for [REDACTED] second line"
    assert record["evidence"] == [] and record["result"] == {}


def test_a_failed_question_keeps_the_passages_it_found_and_says_where_it_failed(items):
    failed = ask.QuestionFailed(ask.GENERATION, items[:2], RuntimeError("FIXTURE outage"))
    record = keep("FIXTURE?", [MANIFEST, OTHER], error=failed)

    assert stored() == [record]
    assert (record["error"], record["failed_at"]) == ("RuntimeError: FIXTURE outage", "generation")
    assert [(e["handle"], e["chunk_id"], e["document_id"]) for e in record["evidence"]] == [
        (i.handle, i.chunk["chunk_id"], i.chunk["document_id"]) for i in items[:2]]


def test_a_failed_question_of_several_sources_still_names_them_and_its_instruction():
    record = keep("FIXTURE?", [MANIFEST, OTHER], error=RuntimeError("FIXTURE outage"))

    assert record["collection"] == {
        "document_ids": ["fixture-document", "other-document"], "prompt": "collection_v1.md",
        "prompt_sha256_12": ask.collection_prompt()[1], "per_source_passages": runs.settings.per_source_passages}


def test_a_log_that_cannot_be_written_is_said_so_and_the_record_is_still_returned(outcome, tmp_path, monkeypatch):
    blocked = tmp_path / "a-file"
    blocked.write_text("FIXTURE")
    monkeypatch.setattr(runs, "settings", dataclasses.replace(runs.settings, runs_path=blocked / "runs.jsonl"))

    record = keep("FIXTURE?", outcome=outcome)

    assert record["result"] == outcome.result and runs.write_problem(record)
    assert runs.write_problem({}) is None


def test_a_conversation_is_one_documents_questions_or_every_several_source_question(outcome):
    keep("one", outcome=outcome)
    keep("other", [OTHER], outcome=outcome)
    keep("both", [MANIFEST, OTHER], outcome=outcome)
    keep("both, the other way round", [OTHER, MANIFEST], outcome=outcome)

    assert [r["question"] for r in runs.conversation("fixture-document")] == ["one"]
    assert [r["question"] for r in runs.conversation("other-document")] == ["other"]
    assert [r["question"] for r in runs.conversation(None)] == ["both", "both, the other way round"]


def test_a_reopened_answer_keeps_the_model_and_the_instruction_it_was_made_with(items, answer, chunks):
    record = {"question": "FIXTURE?", "model": "fixture-older-model", "result": answer(), "validation_failures": [],
              "evidence": [{"handle": "E1", "chunk_id": chunks[0]["chunk_id"], "score": 0.5}],
              "prompt_sha256_12": "p", "collection": {"prompt_sha256_12": "c"}}

    outcome, unresolved = runs.as_outcome(record, chunks)

    assert unresolved == [] and (outcome.model, outcome.collection_prompt_hash) == ("fixture-older-model", "c")
