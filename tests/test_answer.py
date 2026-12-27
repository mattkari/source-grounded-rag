"""The answer contract — `answer.py` (ADR 0020): one place for what an answer is."""

from __future__ import annotations

import json

import pytest

import answer as contract
import ask
import evaluate
import runs
from article import assemble

QUESTION = "FIXTURE: what did the lighthouse keeper log about lamp oil?"
MANIFEST = {"document_id": "fixture-document"}

WRONG_SHAPES = {
    "empty": {},
    "not an object": ["FIXTURE"],
    "a made-up verdict": {"evidence_sufficiency": "probably"},
    "text where a list belongs": {"limitations": "FIXTURE a string"},
    "an unknown field": {"confidence": "high"},
}


@pytest.fixture(params=WRONG_SHAPES, ids=str)
def wrong(request, answer):
    given = WRONG_SHAPES[request.param]
    return given if not given or isinstance(given, list) else answer(**given)


def test_a_wrong_shape_is_a_failed_question_that_keeps_the_raw_answer(fixture_index, monkeypatch, wrong):
    calls = []
    monkeypatch.setattr(ask, "call_model", lambda question, items: (calls.append(question), (wrong, "fixturehash"))[1])
    vectors, chunks, _ = ask.load_index()

    with pytest.raises(ask.QuestionFailed) as failed:
        ask.run_query(QUESTION, vectors, chunks)
    record = runs.record(question=QUESTION, manifests=[MANIFEST], shell=runs.WEB, error=failed.value)

    assert failed.value.stage == ask.VALIDATION and calls == [QUESTION]                    # and not asked again
    assert record["result"] == wrong and record["evidence"] and record["failed_at"] == "validation"
    assert record["error"].startswith("SchemaViolation: ")
    assert [json.loads(json.dumps(r)) for r in runs.load()] == [record]


def test_a_well_formed_answer_has_no_shape_problem(answer):
    assert contract.shape_problems(answer()) == [] and contract.shape_problems(answer(answer=None)) == []


def test_a_drafted_section_and_a_suggestion_are_held_to_the_same_shape(items, monkeypatch, wrong):
    monkeypatch.setattr(ask, "call_model", lambda question, items, instructions=None: (wrong, "fixturehash"))

    for call in (lambda: ask.draft_from_evidence("FIXTURE brief", items), lambda: ask.suggest_from_text("FIXTURE", "x")):
        with pytest.raises(contract.SchemaViolation):
            call()


def test_a_saved_section_with_the_wrong_shape_is_blocked_with_the_reason(items, wrong):
    reason = assemble.block_reason(ask.QueryOutcome("FIXTURE brief", wrong, items, [], "fixturehash"))

    assert reason.startswith("the answer could not be read: ")


def test_a_reopened_answer_is_checked_for_shape_and_keeps_its_recorded_verdict(chunks, answer):
    record = {"question": QUESTION, "evidence": [], "validation_failures": [], "result": answer(answer="FIXTURE p. 12.")}

    outcome, _ = runs.as_outcome(record, chunks)
    assert outcome.failures == []                                     # it would fail today; what was decided stands
    with pytest.raises(contract.SchemaViolation):
        runs.as_outcome({**record, "result": {}}, chunks)


@pytest.mark.parametrize("claim", ["p. 12", "pp. 12–14", "page 12", "Pages 12-14"])
@pytest.mark.parametrize("field", contract.PRINTED_FIELDS)
def test_validation_and_the_evaluation_see_the_same_page_numbers(items, answer, field, claim):
    text = f"FIXTURE see {claim} [E1]."
    result = answer(**{field: text if field == "answer" else [text]})

    assert any(f.startswith("invented_page_reference") for f in ask.validate(result, items))
    assert evaluate.extract_page_claims(result, {"12"})[0] == {"label": "12", "exists": True}


def test_a_reading_is_numbered_scrubbed_and_in_the_order_notes_are_first_used(items, answer):
    reading = contract.read(answer(
        answer="FIXTURE one [E3].", limitations=["FIXTURE a limit [E2] [E9]."], ai_interpretation=["FIXTURE a reading [E1]."],
        unsupported_by_evidence=["FIXTURE a gap [E3] [E1, E2]."], citations_used=["E1", "E2", "E3"]), items)

    assert not reading.refused
    assert (reading.answer, reading.interpretation) == ("FIXTURE one ¹.", ["FIXTURE a reading ²."])
    assert reading.limits == [f"FIXTURE a limit ³ {ask.UNRESOLVED_NOTE}."]
    assert reading.gaps == [f"FIXTURE a gap ¹ {ask.UNRESOLVED_NOTE}."]
    assert [(n, item.handle) for n, item in reading.notes] == [(1, "E3"), (2, "E1"), (3, "E2")]


@pytest.mark.parametrize("overrides", [{"evidence_sufficiency": "insufficient"}, {"answer": None}])
def test_a_refusal_never_carries_answer_prose(items, answer, overrides):
    reading = contract.read(answer(**overrides), items)

    assert reading.refused and reading.answer is None
