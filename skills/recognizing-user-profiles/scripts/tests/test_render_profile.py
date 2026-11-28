"""Tests for render_profile.py. Run from the skill folder:

    python -m unittest discover -s scripts/tests -v
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))

import render_profile as rp  # noqa: E402

ENV = "email-ana@uni.example"


def cand(section, value, confidence="high", change=None, **extra):
    label = {"high": "EVIDENCE", "moderate": "NEEDS VALIDATION", "none": "NEEDS CLARIFICATION"}[confidence]
    c = {"section": section, "value": value, "status": None, "type": None, "confidence": confidence,
         "tag": f"[{label}: test]", "rule_id": "R-TEST", "evidence": ["label + subjects", "4 months"],
         "last_seen": "2026-11-20", "change": change}
    c.update(extra)
    return c


CANDIDATES = {
    "environment": ENV, "rules_version": 1, "as_of": "2026-11-28",
    "candidates": [
        cand("Identity", "Undergraduate student"),
        cand("Projects / Courses", "Atlas", status="active", type="project", first_seen="2026-06-02"),
        cand("Key contacts", "prof@uni.example", "moderate"),
        cand("Responsibilities and rhythms", "Avance tesis", type="monthly"),
        cand("Organizing style", "filer"),
        cand("Focus areas", None, "none"),
    ],
    "clarifications": ["Which area?"],
}
AGGREGATE = {"environment": ENV, "env_type": "email", "window": {"from": "2026-06-01", "to": "2026-11-28"},
             "sensitive_zones": [{"path": "Monitoria/Notas", "kind": "third_party"}]}
PROFILE = """---
environment: email-ana@uni.example
env_type: email
profile_type: education
language: es
created: 2026-03-02
updated: 2026-09-01
window:
  from: 2026-03-01
  to: 2026-09-01
rules_version: 1
---

# Profile: email-ana@uni.example

## Projects / Courses

| Name | Status | Period | Signals | Where it lives | Last seen | Tag |
|---|---|---|---|---|---|---|
| Tesis | active | 2025-02 → | Label | Label "Tesis" | 2026-05-01 | [EVIDENCE: label] |
| Orbita | active | 2026-01 → | Label | Label "Orbita" | 2026-09-01 | [EVIDENCE: label] |

## Interests

| Topic | Scope | Type | Signals | Use when organizing | Last seen | Tag |
|---|---|---|---|---|---|---|
| Chess | personal | temporary | Replies | — | 2025-10-01 | [EVIDENCE: replies] |

## Rejected

| Rejected line | Date |
|---|---|
| Interests › Photography | 2026-09-10 |
"""


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cand_path = self.tmp / f"candidates-{ENV}.json"
        self.agg_path = self.tmp / f"signals-{ENV}.aggregate.json"
        self.cand_path.write_text(json.dumps(CANDIDATES), encoding="utf-8")
        self.agg_path.write_text(json.dumps(AGGREGATE), encoding="utf-8")
        self.profiles = self.tmp / "profiles"
        self.profiles.mkdir()
        self.profile = self.profiles / f"profile-{ENV}.md"
        self.work = self.tmp / "work"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_main(self, *argv) -> tuple[int, str]:
        err = StringIO()
        with redirect_stderr(err):
            code = rp.main(list(argv))
        return code, err.getvalue()

    def draft(self, *extra) -> str:
        code, err = self.run_main("draft", str(self.cand_path), "--aggregate", str(self.agg_path),
                                  "--out-dir", str(self.work), *extra)
        self.assertEqual(code, 0, err)
        return (self.work / f"profile-{ENV}.draft.md").read_text(encoding="utf-8")

    def test_draft_has_every_template_section(self):
        text = self.draft("--profile-type", "education", "--language", "es")
        for section, columns in rp.read_template():
            self.assertIn(f"## {section}\n\n| " + " | ".join(columns) + " |", text)
        self.assertIn("profile_type: education", text)
        self.assertIn("  from: 2026-06-01", text)

    def test_draft_rows(self):
        text = self.draft()
        self.assertIn("| Atlas | active | 2026-06 → | label + subjects, 4 months | — | 2026-11-20 | [EVIDENCE: test] |", text)
        self.assertIn("| — | prof@uni.example | — | — | [NEEDS VALIDATION: test] |", text)
        self.assertIn("| Avance tesis | monthly |", text)
        self.assertIn("| — | — | [NEEDS CLARIFICATION: test] |", text)
        self.assertIn("| Monitoria/Notas |", text.replace('Label "Monitoria/Notas"', "Monitoria/Notas"))
        self.assertFalse(self.profile.exists())  # draft mode never touches profiles/

    def test_cells_cannot_break_the_table(self):
        data = json.loads(self.cand_path.read_text(encoding="utf-8"))
        data["candidates"].append(cand("Interests", "a | b\nc"))
        self.cand_path.write_text(json.dumps(data), encoding="utf-8")
        self.assertIn("| a / b c |", self.draft())

    def test_merge_with_profile_and_diff(self):
        self.profile.write_text(PROFILE, encoding="utf-8")
        data = json.loads(self.cand_path.read_text(encoding="utf-8"))
        data["candidates"] += [
            cand("Projects / Courses", "Tesis", change="inactive", status="inactive"),
            cand("Projects / Courses", "Orbita", change="closed", status="closed", last_seen="2026-09-01"),
            cand("Interests", "Chess", change="inactive"),
        ]
        for c in data["candidates"]:
            if c["value"] == "Atlas":
                c["change"] = "added"
        self.cand_path.write_text(json.dumps(data), encoding="utf-8")
        text = self.draft("--profile", str(self.profile))
        self.assertIn("| Tesis | inactive |", text)
        self.assertIn("| Orbita | closed | 2026-01 → 2026-09 |", text)
        self.assertIn("| Chess (inactive) | personal |", text)
        self.assertIn("| Interests › Photography | 2026-09-10 |", text)  # Rejected kept
        self.assertIn("created: 2026-03-02", text)
        diff = (self.work / f"profile-{ENV}.diff.md").read_text(encoding="utf-8")
        self.assertIn("| added | Projects / Courses › Atlas |", diff)
        self.assertIn("| inactive | Projects / Courses › Tesis |", diff)
        self.assertIn("| closed | Projects / Courses › Orbita |", diff)
        self.assertIn("| inactive | Interests › Chess |", diff)
        self.assertEqual(self.profile.read_text(encoding="utf-8"), PROFILE)

    def test_draft_refuses_profiles_folder(self):
        self.profile.write_text(PROFILE, encoding="utf-8")
        code, err = self.run_main("draft", str(self.cand_path), "--profile", str(self.profile),
                                  "--out-dir", str(self.profiles))
        self.assertEqual(code, 1)
        self.assertIn("profiles/", err)

    def test_write_keeps_history(self):
        self.profile.write_text(PROFILE, encoding="utf-8")
        self.draft("--profile", str(self.profile))
        draft_path = self.work / f"profile-{ENV}.draft.md"
        code, err = self.run_main("write", str(draft_path), "--profile", str(self.profile))
        self.assertEqual(code, 0, err)
        archived = self.profiles / "history" / f"profile-{ENV}_2026-09-01.md"
        self.assertEqual(archived.read_text(encoding="utf-8"), PROFILE)
        self.assertEqual(self.profile.read_text(encoding="utf-8"), draft_path.read_text(encoding="utf-8"))
        # A second write on a profile with the same updated date never overwrites history.
        self.profile.write_text(PROFILE, encoding="utf-8")
        self.run_main("write", str(draft_path), "--profile", str(self.profile))
        self.assertTrue((self.profiles / "history" / f"profile-{ENV}_2026-09-01_2.md").exists())
        self.assertEqual(archived.read_text(encoding="utf-8"), PROFILE)

    def test_write_removes_only_working_files(self):
        self.draft()
        draft_path = self.work / f"profile-{ENV}.draft.md"
        keep = self.tmp / "notes.txt"
        keep.write_text("mine", encoding="utf-8")
        code, err = self.run_main("write", str(draft_path), "--profile", str(self.profile),
                                  "--remove-working", str(keep))
        self.assertEqual(code, 1)
        self.assertIn("not working files", err)
        self.assertTrue(keep.exists())
        code, _ = self.run_main("write", str(draft_path), "--profile", str(self.profile),
                                "--remove-working", str(self.cand_path), str(self.agg_path))
        self.assertEqual(code, 0)
        self.assertFalse(self.cand_path.exists() or self.agg_path.exists())
        self.assertTrue(self.profile.exists())

    def test_write_refuses_placeholder_and_wrong_environment(self):
        data = json.loads(self.cand_path.read_text(encoding="utf-8"))
        data["candidates"][0]["value"] = rp.ROLE_PLACEHOLDER
        self.cand_path.write_text(json.dumps(data), encoding="utf-8")
        self.draft()
        draft_path = self.work / f"profile-{ENV}.draft.md"
        code, err = self.run_main("write", str(draft_path), "--profile", str(self.profile))
        self.assertEqual(code, 1)
        self.assertIn("Name the role", err)
        other = self.profiles / "profile-local-Docs.md"
        draft_path.write_text(draft_path.read_text(encoding="utf-8").replace(rp.ROLE_PLACEHOLDER, "Student"),
                              encoding="utf-8")
        code, err = self.run_main("write", str(draft_path), "--profile", str(other))
        self.assertEqual(code, 1)
        self.assertIn("does not match", err)
        self.assertFalse(other.exists())


if __name__ == "__main__":
    unittest.main()
