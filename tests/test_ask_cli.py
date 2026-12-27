"""`python ask.py` — what it prints, records and exits with. The model is replaced at `ask.call_model`."""

from __future__ import annotations

import dataclasses
import json

import pytest

import ask
import runs


@pytest.fixture
def cli(fixture_index, monkeypatch, capsys):
    def run(reply, *flags):
        def model(question, items):
            if isinstance(reply, BaseException):
                raise reply
            return reply, "fixturehash"

        monkeypatch.setattr(ask, "call_model", model)
        code = ask.main([*flags, "FIXTURE: what did the keeper log?"])
        shown = capsys.readouterr()
        return code, shown.out, shown.err

    return run


def test_an_answered_question_is_recorded_as_asked_from_ask_py(cli, answer):
    code, out, _ = cli(answer())
    (record,) = runs.load()

    assert code == 0 and "FIXTURE answer about the lamp oil ledger" in out
    assert (record["asked_from"], record["document_id"]) == (runs.ASK, "fixture-document")


def test_json_prints_the_record_that_was_logged(cli, answer):
    code, out, _ = cli(answer(), "--json")

    assert code == 0 and [json.loads(out)] == runs.load()


def test_a_failed_validation_is_recorded_and_exits_with_1(cli, answer):
    code, out, _ = cli(answer(answer="FIXTURE [E99].", citations_used=["E99"]), "--json")

    assert code == 1 and [json.loads(out)] == runs.load() and runs.load()[0]["validation_failures"]


@pytest.mark.parametrize("failure", [RuntimeError("FIXTURE outage"), SystemExit("FIXTURE refused")])
def test_a_question_that_fails_is_recorded_and_reported_in_one_line(cli, failure):
    said = f"{type(failure).__name__}: {failure}"
    code, out, err = cli(failure)

    assert code == 1 and out == "" and err == f"!! query failed: {said}\n"
    (record,) = runs.load()
    assert (record["error"], record["failed_at"]) == (said, "generation")
    assert len(record["evidence"]) == ask.settings.top_k           # what it had found is kept


def test_with_json_a_failed_question_prints_its_record(cli):
    code, out, err = cli(RuntimeError("FIXTURE outage"), "--json")

    assert code == 1 and [json.loads(out)] == runs.load() and "query failed" in err


def test_a_log_that_cannot_be_written_warns_on_stderr_and_leaves_the_output_clean(cli, answer, tmp_path, monkeypatch):
    blocked = tmp_path / "a-file"
    blocked.write_text("FIXTURE")
    monkeypatch.setattr(runs, "settings", dataclasses.replace(runs.settings, runs_path=blocked / "runs.jsonl"))

    code, out, err = cli(answer(), "--json")

    assert code == 0 and "_persist_error" not in json.loads(out)
    assert "could not be saved to the run log" in err
