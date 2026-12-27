"""The interactive loop — `main.py`. The model is replaced at `ask.call_model` and nowhere else."""

from __future__ import annotations

import json

import pytest

import ask
import main
import runs


@pytest.fixture
def session(fixture_index, monkeypatch):
    """Run one session: type the questions, answer each with a payload or an exception."""
    manifest = ask.settings.index_dir / "manifest.json"
    manifest.write_text(json.dumps({**fixture_index, "embedding_dim": 64}), encoding="utf-8")

    def run(typed: list[str], replies: list) -> int:
        lines, script = iter(typed), iter(replies)

        def model(question, items):
            reply = next(script)
            if isinstance(reply, BaseException):
                raise reply
            return reply, "fixturehash"

        monkeypatch.setattr("builtins.input", lambda prompt="": next(lines))
        monkeypatch.setattr(ask, "call_model", model)
        monkeypatch.setattr("sys.argv", ["main.py"])
        return main.main()

    return run


@pytest.mark.parametrize("failure", [
    RuntimeError("FIXTURE provider outage"),
    SystemExit("FIXTURE: Model declined the request"),       # how ask.call_model reports a refusal
])
def test_a_question_that_fails_is_reported_and_the_session_goes_on(session, answer, capsys, failure):
    status = session(["FIXTURE first?", "FIXTURE second?", "exit"], [failure, answer()])
    shown = capsys.readouterr()

    assert status == 0
    assert f"!! query failed: {type(failure).__name__}: {failure}" in shown.err
    assert "FIXTURE answer about the lamp oil ledger ¹." in shown.out
    assert "Session ended — 1 question(s) asked." in shown.out
    answered, failed = runs.load()                                 # newest first; both are on record
    assert [r["asked_from"] for r in (failed, answered)] == [runs.MAIN] * 2
    assert failed["error"] == f"{type(failure).__name__}: {failure}" and "error" not in answered
