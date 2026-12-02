"""Tests for profile_io.py: reading profiles and line references."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))

import profile_io  # noqa: E402

PROFILE = """---
environment: local-Documentos
updated: 2026-11-01
---

# Profile: local-Documentos

## Interests

| Topic | Tag |
|---|---|
| Fotografia | [EVIDENCE: user] |

## Rejected

| Rejected line | Date |
|---|---|
| Interests › Ajedrez | 2026-10-02 |
"""


class ProfileIoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_parse_profile(self):
        path = self.tmp / "profile-local-Documentos.md"
        path.write_text(PROFILE, encoding="utf-8")
        front, sections = profile_io.parse_profile(path)
        self.assertEqual(front["environment"], "local-Documentos")
        self.assertEqual(sections["Interests"], [{"Topic": "Fotografia", "Tag": "[EVIDENCE: user]"}])
        self.assertEqual(profile_io.split_line_ref(sections["Rejected"][0]["Rejected line"]),
                         ("Interests", "Ajedrez"))

    def test_line_ref_round_trip(self):
        ref = profile_io.line_ref("Projects / Courses", "Thesis")
        self.assertEqual(ref, "Projects / Courses › Thesis")
        self.assertEqual(profile_io.split_line_ref(ref), ("Projects / Courses", "Thesis"))
        self.assertEqual(profile_io.split_line_ref("Thesis"), ("", "Thesis"))

    def test_missing_file_raises_oserror(self):
        with self.assertRaises(OSError):
            profile_io.parse_profile(self.tmp / "missing.md")


if __name__ == "__main__":
    unittest.main()
