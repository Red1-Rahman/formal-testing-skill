from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import _helpers as h
import check_sync as cs

try:
    import validate_coverage as vc
except SystemExit:  # pydantic is not installed
    vc = None

GOOD = {
    "id": "buf", "property": "no overflow", "tool": "Lean 4.37.1",
    "artifact": "verification/lean/P.lean", "covers": ["src/a.rs"], "synced_commit": "UNSYNCED",
}


def manual_valid(doc: dict) -> bool:
    """The stdlib validator's verdict for a whole file."""
    ids: set[str] = set()
    for i, e in enumerate(doc["entries"]):
        entry, errs = cs.validate_entry(e, i)
        if entry is None or entry["id"] in ids:
            return False
        ids.add(entry["id"])
    return True


@unittest.skipIf(vc is None, "pydantic not installed")
class Parity(unittest.TestCase):
    CASES = {
        "good": [GOOD],
        "good with notes and sha": [{**GOOD, "notes": "x", "synced_commit": "0123abc"}],
        "missing field": [{k: v for k, v in GOOD.items() if k != "tool"}],
        "unknown field": [{**GOOD, "cover": ["src"]}],
        "bad commit": [{**GOOD, "synced_commit": "latest"}],
        "option-like commit": [{**GOOD, "synced_commit": "--output=x"}],
        "parent path": [{**GOOD, "covers": ["../x"]}],
        "absolute path": [{**GOOD, "covers": ["/etc/passwd"]}],
        "drive path": [{**GOOD, "artifact": "C:/x"}],
        "empty covers": [{**GOOD, "covers": []}],
        "bad id": [{**GOOD, "id": "has space"}],
        "duplicate ids": [GOOD, dict(GOOD)],
    }

    def test_same_verdict_as_stdlib_validator(self):
        for label, entries in self.CASES.items():
            doc = {"entries": entries}
            try:
                vc.CoverageFile.model_validate(doc)
                pyd = True
            except Exception:
                pyd = False
            self.assertEqual(manual_valid(doc), pyd, label)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "coverage.json"
            f.write_text(json.dumps({"entries": [GOOD]}), encoding="utf-8")
            code, out, _ = h.run_main(vc.main, ["--file", str(f)])
            self.assertEqual(0, code, out)
            f.write_text(json.dumps({"entries": [{**GOOD, "synced_commit": "nope"}]}), encoding="utf-8")
            code, out, _ = h.run_main(vc.main, ["--file", str(f)])
            self.assertEqual(1, code)
            self.assertIn("synced_commit", out)
            code, _, err = h.run_main(vc.main, ["--file", str(Path(d) / "missing.json")])
            self.assertEqual(2, code)

    def test_json_schema(self):
        code, out, _ = h.run_main(vc.main, ["--json-schema"])
        self.assertEqual(0, code)
        self.assertIn("CoverageEntry", json.loads(out)["$defs"])


if __name__ == "__main__":
    unittest.main()
