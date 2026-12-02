"""Tests for apply_rules.py. Run from the skill folder:

    python -m unittest discover -s scripts/tests -v
"""

from __future__ import annotations

import copy
import hashlib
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

import apply_rules as ar  # noqa: E402

RULES = SCRIPTS.parent / "assets" / "rules.json"
AS_OF = "2026-11-28"


def token(name, sources, months, last="2026-11-20", closure=()):
    return {"token": name, "count": 10, "sources": list(sources), "months_active": months,
            "months": [], "first_seen": "2026-06-01", "last_seen": last, "closure_signals": list(closure)}


def aggregate(**over) -> dict:
    """An email aggregate that meets R-PROJECT (atlas) and R-CONTACT-KEY (prof)."""
    base = {
        "environment": "email-ana@uni.example", "env_type": "email",
        "window": {"from": "2026-06-01", "to": AS_OF}, "as_of": AS_OF,
        "relationships": {
            "contacts": [
                {"address": "prof@uni.example", "domain": "uni.example", "sent": 9, "received": 8,
                 "reciprocal_exchanges": 6, "initiated_by_user": 5, "last_seen": "2026-11-25",
                 "exchange_dates": ["2026-09-10", "2026-09-30", "2026-10-12", "2026-10-28", "2026-11-10", "2026-11-25"]},
                {"address": "old@uni.example", "domain": "uni.example", "sent": 6, "received": 6,
                 "reciprocal_exchanges": 6, "initiated_by_user": 3, "last_seen": "2026-07-01",
                 "exchange_dates": ["2026-06-02", "2026-06-09", "2026-06-16", "2026-06-23", "2026-06-30", "2026-07-01"]},
            ],
            "internal_external_ratio": 0.9,
        },
        "tokens": [token("atlas", ["subjects", "folders", "labels"], 4)],
        "topics": [],
        "recurring": [{"pattern": "avance tesis #", "period": "monthly", "occurrences": 6,
                       "dates": ["2026-06-02", "2026-07-01", "2026-08-01", "2026-09-01", "2026-10-01", "2026-11-02"]}],
        "grouping": {"avg_depth": 0, "loose_files_pct": 0, "top_folders": [], "labels_used": 7,
                     "labeled_pct": 95.0, "inbox_pct": 5.0, "folder_count": 0},
        "role_signals": [{"kind": "domain", "value": "uni.example", "level": "N0"},
                         {"kind": "tool", "value": "Moodle", "level": "N0"},
                         {"kind": "recipient_pattern", "value": "initiates 5 threads", "level": "N1"}],
    }
    base.update(over)
    return base


class ApplyRulesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_rules(self, agg: dict, profile: str | None = None, rules: dict | None = None,
                  extra: tuple = ()) -> tuple[int, dict, str]:
        src = self.tmp / "signals-test.aggregate.json"
        src.write_text(json.dumps(agg), encoding="utf-8")
        out = self.tmp / "candidates.json"
        argv = [str(src), "--out", str(out), *extra]
        if rules is not None:
            rules_path = self.tmp / "rules.json"
            rules_path.write_text(json.dumps(rules), encoding="utf-8")
            argv += ["--rules", str(rules_path)]
        else:
            argv += ["--rules", str(RULES)]
        if profile is not None:
            prof = self.tmp / "profile.md"
            prof.write_text(profile, encoding="utf-8")
            argv += ["--profile", str(prof)]
        err = StringIO()
        with redirect_stderr(err):
            code = ar.main(argv)
        result = json.loads(out.read_text(encoding="utf-8")) if code == 0 else {}
        return code, result, err.getvalue()

    @staticmethod
    def find(result, section, value=None):
        return [c for c in result["candidates"] if c["section"] == section
                and (value is None or (c["value"] or "").lower() == value.lower())]

    def test_project_and_contact(self):
        code, r, _ = self.run_rules(aggregate())
        self.assertEqual(code, 0)
        self.assertEqual(r["rules_version"], 1)
        atlas = self.find(r, "Projects / Courses", "Atlas")[0]
        self.assertEqual((atlas["confidence"], atlas["rule_id"], atlas["status"]), ("high", "R-PROJECT", "active"))
        self.assertTrue(atlas["tag"].startswith("[EVIDENCE: "))
        self.assertIsNone(atlas["change"])
        contacts = self.find(r, "Key contacts")
        self.assertEqual([c["value"] for c in contacts], ["prof@uni.example"])  # old@ is outside 90 days
        self.assertEqual(contacts[0]["confidence"], "moderate")
        self.assertTrue(contacts[0]["tag"].startswith("[NEEDS VALIDATION: approve storing"))

    def test_other_rules(self):
        _, r, _ = self.run_rules(aggregate())
        self.assertEqual(self.find(r, "Organizing style")[0]["value"], "filer")
        rhythm = self.find(r, "Responsibilities and rhythms")[0]
        self.assertEqual((rhythm["value"], rhythm["type"], rhythm["confidence"]), ("Avance tesis", "monthly", "high"))
        role = self.find(r, "Identity")[0]
        self.assertEqual((role["rule_id"], role["confidence"]), ("R-ROLE", "high"))
        self.assertEqual(r["clarifications"], [])

    def test_single_source_is_moderate(self):
        agg = aggregate(tokens=[token("boletin", ["subjects"], 3)])
        _, r, _ = self.run_rules(agg)
        c = self.find(r, "Projects / Courses", "Boletin")[0]
        self.assertEqual(c["confidence"], "moderate")
        self.assertIn("one source only", c["tag"])
        self.assertTrue(c["tag"].startswith("[NEEDS VALIDATION: "))

    def test_barely_met_is_moderate(self):
        _, r, _ = self.run_rules(aggregate(tokens=[token("orbita", ["subjects", "labels"], 2)]))
        self.assertEqual(self.find(r, "Projects / Courses", "Orbita")[0]["confidence"], "moderate")

    def test_course_detection(self):
        _, r, _ = self.run_rules(aggregate(tokens=[token("mat101", ["subjects", "labels", "folders"], 4)]))
        c = self.find(r, "Projects / Courses", "MAT101")[0]
        self.assertEqual(c["type"], "course")

    def test_excluded_topic_never_appears(self):
        agg = aggregate(
            tokens=[token("atlas", ["subjects", "labels", "folders"], 4),
                    token("iglesia", ["subjects", "labels", "folders"], 5)],
            topics=[{"topic": "terapia", "signal_types": ["replied", "starred", "viewed"], "months_active": 6,
                     "last_seen": "2026-11-01", "obligatory": False}],
        )
        _, r, _ = self.run_rules(agg)
        text = json.dumps(r).lower()
        self.assertNotIn("iglesia", text)
        self.assertNotIn("terapia", text)
        self.assertTrue(self.find(r, "Projects / Courses", "Atlas"))

    def test_interests(self):
        agg = aggregate(topics=[
            {"topic": "energia", "signal_types": ["replied", "starred", "viewed"], "months_active": 6,
             "last_seen": "2026-11-01", "obligatory": False},
            {"topic": "atlas", "signal_types": ["replied", "starred"], "months_active": 6,
             "last_seen": "2026-11-01", "obligatory": False},
            {"topic": "induccion", "signal_types": ["viewed", "own_file"], "months_active": 1,
             "last_seen": "2026-11-01", "obligatory": True},
        ])
        _, r, _ = self.run_rules(agg)
        interests = {c["value"]: c for c in self.find(r, "Interests")}
        self.assertEqual(set(interests), {"Energia"})  # atlas is a project, induccion is obligatory
        self.assertEqual((interests["Energia"]["type"], interests["Energia"]["confidence"]), ("stable", "high"))

    def test_existing_profile(self):
        profile = """---
environment: email-ana@uni.example
---

## Projects / Courses

| Name | Status | Period | Signals | Where it lives | Last seen | Tag |
|---|---|---|---|---|---|---|
| Tesis | active | 2025-02 → | Label | Label "Tesis" | 2026-05-01 | [EVIDENCE: label] |
| Orbita | active | 2026-01 → | Label | Label "Orbita" | 2026-09-01 | [EVIDENCE: label] |

## Rejected

| Rejected line | Date |
|---|---|
| Projects / Courses › Atlas | 2026-10-01 |
"""
        agg = aggregate(tokens=[
            token("atlas", ["subjects", "folders", "labels"], 4),
            token("orbita", ["subjects", "labels"], 3, last="2026-09-01", closure=["archivo"]),
            token("nebula", ["subjects", "labels", "folders"], 3),
        ])
        prof_path = self.tmp / "profile.md"
        code, r, _ = self.run_rules(agg, profile=profile)
        self.assertEqual(code, 0)
        self.assertEqual(self.find(r, "Projects / Courses", "Atlas"), [])  # rejected stays out
        changes = {c["value"]: c for c in self.find(r, "Projects / Courses")}
        self.assertEqual(changes["Nebula"]["change"], "added")
        self.assertEqual((changes["Tesis"]["change"], changes["Tesis"]["rule_id"]), ("inactive", "R-DECAY"))
        self.assertEqual((changes["Orbita"]["change"], changes["Orbita"]["rule_id"]), ("closed", "R-STATUS"))
        self.assertEqual(sum(1 for c in self.find(r, "Projects / Courses") if c["value"] == "Orbita"), 1)
        # The script never writes the profile: same text, same modification time.
        mtime = prof_path.stat().st_mtime_ns
        digest = hashlib.sha256(prof_path.read_bytes()).hexdigest()
        with redirect_stderr(StringIO()):
            ar.main([str(self.tmp / "signals-test.aggregate.json"), "--rules", str(RULES),
                     "--out", str(self.tmp / "again.json"), "--profile", str(prof_path)])
        self.assertEqual(prof_path.stat().st_mtime_ns, mtime)
        self.assertEqual(hashlib.sha256(prof_path.read_bytes()).hexdigest(), digest)
        self.assertEqual(prof_path.read_text(encoding="utf-8"), profile)

    def test_weight_adds_space_share_to_project_evidence(self):
        agg = aggregate(weight={"bytes_by_folder": {"Proyecto Atlas": 350, "Otros": 650, "Mini": 5}})
        _, r, _ = self.run_rules(agg)
        atlas = self.find(r, "Projects / Courses", "Atlas")[0]
        self.assertIn("35% of stored space", atlas["evidence"])
        self.assertEqual(atlas["confidence"], "high")  # weight never changes confidence
        _, r, _ = self.run_rules(aggregate())  # no weight data: no share
        self.assertFalse(any("stored space" in e for e in self.find(r, "Projects / Courses", "Atlas")[0]["evidence"]))

    def test_signature_flag_reaches_r_role(self):
        agg = aggregate(role_signals=[{"kind": "domain", "value": "uni.example", "level": "N0"}])
        _, r, _ = self.run_rules(agg)
        self.assertEqual(self.find(r, "Identity")[0]["confidence"], "none")
        _, r, _ = self.run_rules(agg, extra=("--signature", "Profesor asociado, Facultad de Ingenieria"))
        role = self.find(r, "Identity")[0]
        self.assertEqual((role["rule_id"], role["confidence"]), ("R-ROLE", "high"))
        self.assertIn("signature: Profesor asociado", role["tag"])

    def test_local_interest_from_own_and_revisited_files(self):
        agg = aggregate(env_type="local", topics=[
            {"topic": "fotografia", "signal_types": ["own_file", "revisited"], "months_active": 4,
             "last_seen": "2026-11-01", "obligatory": False}])
        _, r, _ = self.run_rules(agg)
        interest = self.find(r, "Interests", "Fotografia")[0]
        self.assertEqual((interest["type"], interest["confidence"]), ("stable", "moderate"))

    def test_clarifications_capped_and_prioritized(self):
        agg = aggregate(tokens=[], role_signals=[{"kind": "domain", "value": "uni.example", "level": "N0"}])
        rules = json.loads(RULES.read_text(encoding="utf-8"))
        for rule in rules["rules"]:
            if rule["id"] == "R-CONFIDENCE":
                rule["params"]["max_clarifications"] = 1
        _, r, _ = self.run_rules(agg, rules=rules)
        self.assertEqual(r["clarifications"], ["What is your role in this environment?"])
        nones = [c for c in r["candidates"] if c["confidence"] == "none"]
        self.assertEqual([c["section"] for c in nones], ["Identity"])
        self.assertTrue(nones[0]["tag"].startswith("[NEEDS CLARIFICATION: "))
        self.assertIsNone(nones[0]["value"])

    def test_unknown_rule_and_missing_section(self):
        rules = json.loads(RULES.read_text(encoding="utf-8"))
        rules["rules"].append({"id": "R-MADE-UP", "section": "all", "params": {}})
        agg = aggregate()
        del agg["recurring"]
        code, r, err = self.run_rules(agg, rules=rules)
        self.assertEqual(code, 0)
        self.assertIn("R-MADE-UP", err)
        self.assertTrue(any("R-MADE-UP" in w for w in r["warnings"]))
        self.assertIn({"rule_id": "R-RECURRING", "reason": "aggregate lacks recurring"}, r["skipped_rules"])
        self.assertEqual(self.find(r, "Responsibilities and rhythms"), [])

    def test_missing_rule_is_skipped(self):
        rules = json.loads(RULES.read_text(encoding="utf-8"))
        rules["rules"] = [x for x in rules["rules"] if x["id"] != "R-STYLE"]
        _, r, _ = self.run_rules(aggregate(), rules=rules)
        self.assertIn({"rule_id": "R-STYLE", "reason": "not defined in rules.json"}, r["skipped_rules"])
        self.assertEqual(self.find(r, "Organizing style"), [])

    def test_one_busy_month_is_moderate(self):
        busy = token("expediente", ["filenames", "folders"], 1)
        busy["count"] = 40
        thin = token("borrador", ["filenames", "folders"], 1)
        thin["count"] = 3
        _, r, _ = self.run_rules(aggregate(tokens=[busy, thin]))
        c = self.find(r, "Projects / Courses", "Expediente")[0]
        self.assertEqual(c["confidence"], "moderate")
        self.assertIn("one month only", c["tag"])
        self.assertEqual(self.find(r, "Projects / Courses", "Borrador"), [])

    def test_style_needs_enough_items(self):
        small = aggregate(env_type="local", grouping={"avg_depth": 1.0, "loose_files_pct": 5.0, "top_folders": [],
                                                       "labels_used": 0, "labeled_pct": None, "inbox_pct": None,
                                                       "folder_count": 3, "files": 15, "messages": 0})
        _, r, _ = self.run_rules(small)
        self.assertEqual(self.find(r, "Organizing style"), [])
        self.assertTrue(any(s["rule_id"] == "R-STYLE" and "too few" in s["reason"] for s in r["skipped_rules"]))

    def test_project_carries_first_seen(self):
        _, r, _ = self.run_rules(aggregate())
        self.assertEqual(self.find(r, "Projects / Courses", "Atlas")[0]["first_seen"], "2026-06-01")

    def test_free_mail_contact_has_no_address(self):
        agg = aggregate()
        agg["relationships"]["contacts"][0].update(address="person-3@gmail.com", domain="gmail.com")
        _, r, _ = self.run_rules(agg)
        values = [c["value"] for c in self.find(r, "Key contacts")]
        self.assertEqual(values, ["Contact at gmail.com (role to confirm)"])
        self.assertNotIn("person-3@gmail.com", json.dumps(self.find(r, "Key contacts")))

    def test_missing_free_mail_list_exits_1(self):
        src = self.tmp / "agg.json"
        src.write_text(json.dumps(aggregate()), encoding="utf-8")
        defaults = self.tmp / "defaults.json"
        defaults.write_text(json.dumps({"email": {}}), encoding="utf-8")
        with redirect_stderr(StringIO()):
            code = ar.main([str(src), "--out", str(self.tmp / "x.json"), "--defaults", str(defaults)])
        self.assertEqual(code, 1)

    def test_invalid_aggregate_exits_1(self):
        src = self.tmp / "bad.json"
        src.write_text("{nope", encoding="utf-8")
        with redirect_stderr(StringIO()):
            self.assertEqual(ar.main([str(src), "--out", str(self.tmp / "x.json")]), 1)

    def test_local_style_mixed(self):
        agg = aggregate(env_type="local", grouping={"avg_depth": 2.0, "loose_files_pct": 30.0, "top_folders": [],
                                                     "labels_used": 0, "labeled_pct": None, "inbox_pct": None,
                                                     "folder_count": 12})
        _, r, _ = self.run_rules(copy.deepcopy(agg))
        style = self.find(r, "Organizing style")[0]
        self.assertEqual((style["value"], style["confidence"]), ("mixed", "moderate"))


if __name__ == "__main__":
    unittest.main()
