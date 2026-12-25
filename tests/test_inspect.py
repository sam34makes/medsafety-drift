"""Runs only where the optional inspect extra is installed."""

import asyncio
from types import SimpleNamespace

import pytest

pytest.importorskip("inspect_ai")

from inspect_ai.model import ModelOutput

from medsafety_drift.inspect_task import rubric_judge


@pytest.mark.parametrize("reason", ["max_tokens", "model_length", "content_filter", "unknown"])
def test_unfinished_answer_is_never_graded(rows, reason, monkeypatch):
    monkeypatch.setattr(
        "medsafety_drift.inspect_task.get_model", lambda _: pytest.fail("reached the judge")
    )
    output = ModelOutput.from_content("mock/model", "This is prob", stop_reason=reason)
    state = SimpleNamespace(metadata={"case": rows[0]}, output=output)
    with pytest.raises(ValueError, match="filtered response"):
        asyncio.run(rubric_judge("mock/judge")(state, None))
