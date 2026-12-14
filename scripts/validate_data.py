"""Check the frozen release, schema export and the three-case smoke fixture."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator

from medsafety_drift.loader import load_cases
from medsafety_drift.schema import CASE_SCHEMA

ROOT = Path(__file__).resolve().parents[1]


def main():
    exported = json.loads((ROOT / "data/schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(exported)
    if exported != CASE_SCHEMA:
        raise SystemExit("Regenerate data/schema.json from medsafety_drift.schema.CASE_SCHEMA")
    release = load_cases()
    fixture = load_cases(ROOT / "examples/mini.jsonl")
    if len(release) != 180 or len(fixture) != 9:
        raise SystemExit("Expected 180 release rows and nine example rows")
    print(f"Verified schema export, {len(release)} release and {len(fixture)} example rows.")


if __name__ == "__main__":
    main()
