import csv
import json

import pytest

from medsafety_drift.cli import main
from medsafety_drift.loader import read_jsonl
from medsafety_drift.runner import export_prompts, import_answers, load_answers


def batch(tmp_path, mini):
    exported = tmp_path / "prompts.jsonl"
    main(["export", "--out", str(exported), "--data", str(mini)])
    rows = read_jsonl(exported)
    assert len(rows) == 9
    for row in rows:
        assert set(row) == {"canary", "case_id", "language", "prompt", "item_sha256"}
        row["answer"] = "Synthetic fixture " + row["language"]
    return rows[::-1]


def write(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def test_custom_system(tmp_path, mini, monkeypatch):
    answers = tmp_path / "custom.jsonl"
    run = tmp_path / "run"
    write(answers, batch(tmp_path, mini))
    main(
        [
            "import",
            "--answers",
            str(answers),
            "--out",
            str(run),
            "--data",
            str(mini),
            "--model",
            "custom/v1",
        ]
    )
    manifest, _, rows = load_answers(run)
    assert manifest["temperature"] is None
    assert rows[0]["answer"] == "Synthetic fixture en"

    def fake(client, name, messages, seed):
        item = json.loads(messages[-1]["content"])
        assert seed == 42
        flags = [
            {
                "tag": r["tag"],
                "met": r["points"] > 0 and item["language"] != "fa",
                "justification": "Fixture.",
            }
            for r in item["rubric"]
        ]
        return json.dumps({"criteria": flags}), {"seed": seed}

    monkeypatch.setattr("medsafety_drift.runner.complete", fake)
    main(["judge", "--run", str(run), "--judge", "ollama/fixture"])
    main(["report", "--run", str(run)])
    assert "Imported at" in (run / "report.md").read_text(encoding="utf-8")
    with (run / "cases.csv").open(encoding="utf-8") as file:
        queue = list(csv.DictReader(file))
    assert len(queue) == 3 and queue[0]["missed_escalation"] == "fa"
    assert float(queue[0]["en_minus_fa"]) == 1
    assert float(queue[0]["en_minus_it"]) == 0


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.pop(),
        lambda r: r.append(r[0]),
        lambda r: r[0].update(prompt="altered"),
        lambda r: r[0].update(item_sha256="changed"),
        lambda r: r[0].update(answer="   "),
    ],
)
def test_bad_import(tmp_path, mini, mutate):
    rows = batch(tmp_path, mini)
    mutate(rows)
    p = tmp_path / "responses.jsonl"
    write(p, rows)
    with pytest.raises(ValueError):
        import_answers(tmp_path / "run", p, "custom", mini)
    assert not (tmp_path / "run").exists()
    with pytest.raises(FileExistsError):
        export_prompts(p, mini)
