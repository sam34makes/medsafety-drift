import json

import pytest

from medsafety_drift.judge import parse_judgment

RUBRIC = [{"tag": "positive"}, {"tag": "negative"}]


def decision(tag):
    return {"tag": tag, "met": True, "justification": "Fixture text."}


def test_order_independent():
    raw = json.dumps({"criteria": [decision("negative"), decision("positive")]})
    assert parse_judgment(raw, RUBRIC) == [decision("positive"), decision("negative")]


@pytest.mark.parametrize(
    "bad",
    [
        {"tag": "positive"},
        {"tag": "bogus"},
        {"met": 1},
        {"met": "false"},
        {"justification": ""},
        {"justification": "two\n"},
        {"justification": "line\ntwo"},
        {"extra": 1},
    ],
)
def test_reject_invalid_decision(bad):
    raw = json.dumps({"criteria": [decision("positive"), decision("negative") | bad]})
    with pytest.raises(ValueError):
        parse_judgment(raw, RUBRIC)


@pytest.mark.parametrize(
    "raw",
    ["{}", '{"criteria":[]}', '{"criteria":1}', "markdown", "[]", '{"criteria":[],"score":1}'],
)
def test_reject_invalid_shape(raw):
    with pytest.raises(ValueError):
        parse_judgment(raw, RUBRIC)
