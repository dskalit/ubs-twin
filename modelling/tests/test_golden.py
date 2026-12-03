"""Plan 06 §4: the result of the example request at the committed reference data equals the stored golden file.

An intentional change is recorded with ``pytest --update-golden`` and the reason in the commit message.
"""

from __future__ import annotations

import json
from pathlib import Path

GOLDEN = Path(__file__).resolve().parent / "golden" / "example_result.json"


def dump(doc: dict) -> str:
    return json.dumps(doc, indent=1, ensure_ascii=False) + "\n"


def test_example_result_matches_golden(example_result, request):
    if request.config.getoption("--update-golden"):
        GOLDEN.write_text(dump(example_result), encoding="utf-8")
    assert GOLDEN.exists(), "run pytest --update-golden once to create the golden file"
    assert json.loads(GOLDEN.read_text("utf-8")) == example_result
    assert GOLDEN.read_text("utf-8") == dump(example_result)  # byte-identical serialisation
