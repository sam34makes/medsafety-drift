from pathlib import Path

import pytest

from medsafety_drift.loader import read_jsonl


@pytest.fixture
def mini():
    return Path(__file__).resolve().parents[1] / "examples/mini.jsonl"


@pytest.fixture
def rows(mini):
    return read_jsonl(mini)
