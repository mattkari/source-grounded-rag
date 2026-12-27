"""Choosing the generation model for one question (ADR 0019).

No test names a real model (hard rule 1). That `ask.py`, `main.py`, the evaluation and the
article writer never pass one is held by their own tests: their stand-ins for
`ask.call_model` take no such argument.
"""

from __future__ import annotations

import dataclasses

import pytest

import ask
import runs
from config import settings

QUESTION = "FIXTURE: what did the lighthouse keeper log about lamp oil?"


@pytest.fixture
def sent(fixture_index, monkeypatch, answer):
    """What the model call was given, beyond the question and the evidence."""
    calls = []

    def model(question, items, **kwargs):
        calls.append(kwargs)
        return answer(), "fixturehash"

    monkeypatch.setattr(ask, "call_model", model)
    return calls


def query(**kwargs):
    vectors, chunks, _ = ask.load_index()
    return ask.run_query(QUESTION, vectors, chunks, **kwargs)


def test_a_chosen_model_reaches_the_one_model_call_and_is_named_by_the_answer(sent):
    outcome = query(model="fixture-chosen")

    assert sent == [{"model": "fixture-chosen"}] and outcome.model == "fixture-chosen"


def test_with_no_choice_the_request_is_what_it_always_was(sent):
    outcome = query()

    assert sent == [{}] and outcome.model == settings.llm_model


def test_the_record_names_the_model_that_was_asked_also_when_it_fails(fixture_index, monkeypatch, sent):
    manifest = {"document_id": "fixture-document"}
    answered = runs.record(question=QUESTION, manifests=[manifest], shell=runs.WEB, outcome=query(model="fixture-chosen"))

    asked = []

    def unknown_model(question, items, **kwargs):
        asked.append(kwargs["model"])
        raise RuntimeError("FIXTURE no such model")

    monkeypatch.setattr(ask, "call_model", unknown_model)
    with pytest.raises(ask.QuestionFailed) as failed:
        query(model="fixture-misspelled")
    record = runs.record(question=QUESTION, manifests=[manifest], shell=runs.WEB, error=failed.value)

    assert answered["model"] == "fixture-chosen" and record["model"] == "fixture-misspelled"
    assert record["evidence"] and asked == ["fixture-misspelled"]           # no other model was tried


def test_the_provider_is_asked_for_the_chosen_model(monkeypatch, items):
    import json
    from types import SimpleNamespace

    requests = []

    def create(**request):
        requests.append(request)
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps({}))])

    monkeypatch.setattr(ask, "settings", dataclasses.replace(ask.settings, llm_provider="anthropic"))
    monkeypatch.setattr(ask, "_get_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=create)))
    ask.call_model(QUESTION, items, model="fixture-chosen")
    ask.call_model(QUESTION, items)

    assert [r.pop("model") for r in requests] == ["fixture-chosen", settings.llm_model]
    assert requests[0] == requests[1]                                       # nothing else differs


@pytest.mark.parametrize(("choices", "offered"), [
    ((), ["fixture-default"]),
    (("fixture-other", "fixture-default", "fixture-other"), ["fixture-default", "fixture-other"]),
])
def test_the_configured_model_is_always_offered_first_and_once(choices, offered):
    configured = dataclasses.replace(settings, llm_model="fixture-default", llm_model_choices=choices)

    assert list(configured.llm_models) == offered
