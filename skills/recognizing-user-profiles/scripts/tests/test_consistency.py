"""Consistency between references, assets and scripts. Run from the skill folder:

    python -m unittest discover -s scripts/tests -v

These checks keep the documentation and the files the scripts read from drifting apart.
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
SKILL = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))

import apply_rules as ar  # noqa: E402
import render_profile as rp  # noqa: E402

RULES = json.loads((SKILL / "assets" / "rules.json").read_text(encoding="utf-8"))
DEFAULTS = json.loads((SCRIPTS / "defaults.json").read_text(encoding="utf-8"))
DOCS = {p: p.read_text(encoding="utf-8") for p in [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]}
INFERENCE = (SKILL / "references" / "inference-rules.md").read_text(encoding="utf-8")


class ConsistencyTest(unittest.TestCase):
    def test_inference_rules_example_equals_rules_json(self):
        embedded = json.loads(re.search(r"```json\n(.*?)```", INFERENCE, re.S).group(1))
        self.assertEqual(embedded, RULES)

    def test_rule_ids_match(self):
        documented = set(re.findall(r"^### (R-[A-Z-]+)", INFERENCE, re.M))
        self.assertEqual(documented, {r["id"] for r in RULES["rules"]})
        self.assertEqual(set(ar.KNOWN_RULES), documented)

    def test_ranges_table_matches_rules_json(self):
        params = {(r["id"], k): v for r in RULES["rules"] for k, v in r["params"].items()}
        rows = re.findall(r"^\| (R-[A-Z-]+) \| `(\w+)` \| ([^|]+) \|", INFERENCE, re.M)
        self.assertTrue(rows)
        for rid, key, value in rows:
            self.assertEqual(json.loads(value.strip()), params.get((rid, key)), f"{rid}.{key}")
        for (rid, key), value in params.items():
            self.assertIn(f"`{key}`", INFERENCE, f"{rid}.{key} is not explained")

    def test_referenced_files_exist(self):
        for path, text in DOCS.items():
            for ref in re.findall(r"(?:references|scripts|assets)/[A-Za-z_./-]+\.(?:md|py|json)", text):
                self.assertTrue((SKILL / ref).exists(), f"{path.name} links to missing {ref}")
            for name in re.findall(r"`([a-z-]+\.md)`", text):
                self.assertTrue((SKILL / "references" / name).exists() or (SKILL / name).exists()
                                or name.startswith("profile-") or name.startswith("suggestions-"),
                                f"{path.name} links to missing {name}")

    def test_default_keys_cited_exist_and_are_cited(self):
        flat = {f"{a}.{b}" for a, s in DEFAULTS.items() if isinstance(s, dict) for b in s}
        cited = set()
        for text in DOCS.values():
            cited |= set(re.findall(r"`((?:email|local|cloud|profile)\.[a-z_]+)`", text))
        self.assertEqual(cited - flat, set(), "cited but missing from defaults.json")
        self.assertEqual(flat - cited, set(), "in defaults.json but never documented")

    def test_profile_sections_agree(self):
        template = [s for s, _ in rp.read_template()]
        schema = (SKILL / "references" / "profile-schema.md").read_text(encoding="utf-8")
        table = re.search(r"\| Section \| Columns \|\n\|---\|---\|\n((?:\|.*\n)+)", schema).group(1)
        documented = [line.split("|")[1].strip() for line in table.strip().splitlines()]
        self.assertEqual(template, documented)
        for section in ar.SECTION_ORDER:
            self.assertIn(section, template)

    def test_template_columns_match_schema(self):
        schema = (SKILL / "references" / "profile-schema.md").read_text(encoding="utf-8")
        for section, columns in rp.read_template():
            row = re.search(rf"^\| {re.escape(section)} \| (.+) \|$", schema, re.M)
            self.assertIsNotNone(row, section)
            self.assertEqual([c.strip() for c in row.group(1).split("·")], columns, section)

    def test_safety_lists_present(self):
        for key in ("excluded_topics", "sensitive_zone_terms", "injection_markers", "injection_verbs",
                    "injection_targets", "person_first_names"):
            self.assertTrue(RULES.get(key), key)
        self.assertTrue(DEFAULTS["email"]["free_mail_domains"])


if __name__ == "__main__":
    unittest.main()
