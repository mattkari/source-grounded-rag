"""The query run log — `runs.py`."""

from __future__ import annotations

import dataclasses
import json

import runs


def test_nothing_key_shaped_in_an_error_reaches_the_run_log(tmp_path, monkeypatch):
    """The log is kept, and can be downloaded from the page (hard rule 3)."""
    monkeypatch.setattr(runs, "settings", dataclasses.replace(runs.settings, runs_path=tmp_path / "runs.jsonl"))
    secret = "sk-" + "F" * 24

    record = runs.append(question="FIXTURE?", result={}, items=[], failures=[], prompt_hash="", manifest={},
                         error=f"AuthenticationError: FIXTURE auth failed for {secret}")

    (stored,) = [json.loads(line) for line in (tmp_path / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert stored["error"] == record["error"] == "AuthenticationError: FIXTURE auth failed for [REDACTED]"
