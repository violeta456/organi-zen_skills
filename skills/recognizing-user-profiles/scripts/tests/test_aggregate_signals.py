"""Tests for aggregate_signals.py. Run from the skill folder:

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

import aggregate_signals as agg  # noqa: E402

USER = "ana@uni.example"
PROF = "prof@uni.example"


def item(id_, kind, name, path, action, by_user, day=None, counterparts=(), thread=None,
         ext=None, size=None, noise=None, **extra):
    it = {
        "id": id_, "kind": kind, "name": name, "path": path, "ext": ext,
        "created": f"{day}T10:00:00-05:00" if day else None, "modified": None,
        "by_user": by_user, "action": action, "counterparts": list(counterparts),
        "thread_id": thread, "size_bytes": size, "noise": noise,
    }
    it.update(extra)
    return it


def email_signals() -> dict:
    msg = lambda *a, **k: item(*a, **k)  # noqa: E731
    items = [
        item("lbl-tesis", "label", "Tesis", [], None, True),
        item("lbl-upd", "label", "CATEGORY_UPDATES", [], None, True, noise="system_folder"),
        # Monthly thesis report: sends in four threads.
        msg("m1", "message", "Avance tesis junio", ["Tesis"], "sent", True, "2026-06-02", [PROF], "t1"),
        msg("m2", "message", "Re: Avance tesis junio", ["Tesis"], "received", False, "2026-06-03", [PROF], "t1"),
        msg("m3", "message", "Avance tesis julio", ["Tesis"], "sent", True, "2026-07-01", [PROF], "t2"),
        msg("m4", "message", "", ["INBOX"], "received", False, "2026-07-05", [PROF], "t9"),
        msg("m5", "message", "Avance tesis agosto", ["Tesis"], "sent", True, "2026-08-01", [PROF], "t3"),
        msg("m6", "message", "Re: Avance tesis agosto", ["Tesis"], "received", False, "2026-08-02", [PROF], "t3"),
        msg("m7", "message", "Re: Avance tesis agosto", ["Tesis"], "received", False, "2026-08-03", [PROF], "t3"),
        msg("m8", "message", "Avance tesis septiembre", ["Tesis", "INBOX"], "sent", True, "2026-09-01", [PROF], "t4"),
        msg("m8s", "message", "Avance tesis septiembre", ["Tesis"], "starred", True, "2026-09-01", [], "t4"),
        # One-way: the person writes, nobody answers.
        msg("m9", "message", "Consulta beca", [], "sent", True, "2026-09-10", ["becas@uni.example"], "t5"),
        # Noise: a by_user send to a large list, and an automated notification.
        msg("m10", "message", "Convocatoria voluntariado", [], "sent", True, "2026-09-12",
            ["todos@uni.example"], "t6", noise="large_list"),
        msg("m11", "message", "", ["CATEGORY_UPDATES"], "received", False, "2026-09-13",
            ["noreply@moodle.uni.example"], "t7", noise="automated"),
    ]
    del items[-3]["thread_id"]  # an optional field left out: processed, counted as a warning
    return {
        "environment": f"email-{USER}", "env_type": "email",
        "collected_at": "2026-11-28T10:00:00-05:00",
        "window": {"from": "2026-06-01", "to": "2026-11-28"}, "sampled": False, "items": items,
    }


def local_signals() -> dict:
    f = lambda id_, path, action="modified", by_user=True, day="2026-10-01", **k: item(  # noqa: E731
        id_, "file", id_.rsplit("/", 1)[-1], path, action, by_user, day,
        ext=id_.rsplit(".", 1)[-1], size=1000, **k)
    items = [
        item(".", "folder", "Documentos", "", None, True, depth=0, direct_files=1),
        item("Tesis", "folder", "Tesis", "", None, True, "2026-10-01", depth=1, direct_files=2),
        item("Cursos", "folder", "Cursos", "", None, True, "2026-03-01", depth=1, direct_files=1),
        item("Proyecto/node_modules", "folder", "node_modules", "Proyecto", None, True, noise="system_folder"),
        f("Tesis/capitulo_tesis.docx", "Tesis", day="2026-04-10"),
        f("Tesis/datos_tesis.xlsx", "Tesis", day="2026-09-15"),
        f("Cursos/Parcial MAT-101.pdf", "Cursos", day="2026-03-20"),
        f("loose_notes.txt", ""),
        f("Downloads/paper.pdf", "Downloads", action="received", by_user=False),
        f("Downloads/instalador_zoomus.exe", "Downloads", action="received", by_user=False, noise="installer"),
    ]
    return {
        "environment": "local-Documentos", "env_type": "local",
        "collected_at": "2026-11-28T10:00:00-05:00",
        "window": {"from": "2025-11-28", "to": "2026-11-28"}, "sampled": False, "items": items,
    }


class AggregateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_agg(self, data, raw: str | None = None) -> tuple[int, dict, str]:
        src = self.tmp / "signals-test.json"
        src.write_text(raw if raw is not None else json.dumps(data), encoding="utf-8")
        err = StringIO()
        with redirect_stderr(err):
            code = agg.main([str(src)])
        out = self.tmp / "signals-test.aggregate.json"
        result = json.loads(out.read_text(encoding="utf-8")) if code == 0 else {}
        return code, result, err.getvalue()

    def tokens(self, result) -> dict[str, dict]:
        return {t["token"]: t for t in result["tokens"]}

    # email

    def test_output_has_documented_keys(self):
        code, r, _ = self.run_agg(email_signals())
        self.assertEqual(code, 0)
        for key in ("environment", "env_type", "window", "relationships", "tokens", "recurring", "extensions",
                    "grouping", "attention", "weight", "tools", "monthly_activity", "warnings"):
            self.assertIn(key, r)
        for key in ("avg_depth", "loose_files_pct", "top_folders", "labels_used"):
            self.assertIn(key, r["grouping"])
        for key in ("starred", "viewed_not_owned", "repeated_modifications"):
            self.assertIn(key, r["attention"])
        contact = r["relationships"]["contacts"][0]
        for key in ("address", "domain", "sent", "received", "reciprocal_exchanges", "initiated_by_user", "last_seen"):
            self.assertIn(key, contact)

    def test_reciprocity(self):
        _, r, _ = self.run_agg(email_signals())
        contacts = {c["address"]: c for c in r["relationships"]["contacts"]}
        prof = contacts[PROF]
        # t1 same thread, t9 another thread, t3 twice in one thread counts once. t4 has no reply.
        self.assertEqual(prof["reciprocal_exchanges"], 3)
        self.assertEqual(prof["exchange_dates"], ["2026-06-03", "2026-07-05", "2026-08-02"])
        self.assertEqual((prof["sent"], prof["received"]), (4, 4))
        self.assertEqual(prof["initiated_by_user"], 4)
        self.assertEqual(prof["last_seen"], "2026-09-01")
        self.assertEqual(contacts["becas@uni.example"]["reciprocal_exchanges"], 0)
        self.assertEqual(r["relationships"]["internal_external_ratio"], 1.0)

    def test_token_in_two_sources(self):
        _, r, _ = self.run_agg(email_signals())
        tesis = self.tokens(r)["tesis"]
        self.assertEqual(tesis["sources"], ["subjects", "labels"])
        self.assertEqual(tesis["months_active"], 4)
        self.assertEqual((tesis["first_seen"], tesis["last_seen"]), ("2026-06-02", "2026-09-01"))

    def test_monthly_pattern(self):
        _, r, _ = self.run_agg(email_signals())
        recurring = {p["pattern"]: p for p in r["recurring"]}
        self.assertIn("avance tesis #", recurring)
        self.assertEqual(recurring["avance tesis #"]["period"], "monthly")
        self.assertEqual(recurring["avance tesis #"]["occurrences"], 4)

    def test_noise_stays_out_of_tokens_and_counts_tools(self):
        _, r, _ = self.run_agg(email_signals())
        tokens = self.tokens(r)
        for word in ("voluntariado", "convocatoria", "category", "updates"):
            self.assertNotIn(word, tokens)
        self.assertEqual(r["tools"], [{"sender_or_app": "Moodle", "count": 1}])
        self.assertEqual(r["noise_counts"], {"system_folder": 1, "large_list": 1, "automated": 1})
        self.assertNotIn("todos@uni.example", {c["address"] for c in r["relationships"]["contacts"]})

    def test_email_grouping_and_attention(self):
        _, r, _ = self.run_agg(email_signals())
        self.assertEqual(r["grouping"]["labels_used"], 1)
        self.assertEqual(r["attention"]["starred"], 1)
        self.assertIsNotNone(r["grouping"]["labeled_pct"])
        self.assertIsNotNone(r["grouping"]["inbox_pct"])

    def test_missing_optional_field_is_a_warning(self):
        code, r, _ = self.run_agg(email_signals())
        self.assertEqual(code, 0)
        self.assertEqual(r["warnings"]["items_missing_optional"], 1)
        self.assertEqual(r["warnings"]["fields"], {"thread_id": 1})

    # local

    def test_local_tokens_codes_and_noise(self):
        _, r, _ = self.run_agg(local_signals())
        tokens = self.tokens(r)
        self.assertEqual(tokens["tesis"]["sources"], ["filenames", "folders"])
        self.assertEqual(tokens["tesis"]["months_active"], 3)
        self.assertIn("mat101", tokens)
        for word in ("node", "modules", "instalador", "zoomus", "paper"):
            self.assertNotIn(word, tokens)

    def test_local_grouping_weight_extensions(self):
        _, r, _ = self.run_agg(local_signals())
        g = r["grouping"]
        # Five signal files: three at depth 1, one at the root, one in Downloads (a pile).
        self.assertEqual(g["avg_depth"], 0.8)
        self.assertEqual(g["loose_files_pct"], 40.0)
        self.assertEqual(g["top_folders"][0], {"folder": "Tesis", "files": 2})
        self.assertEqual(g["folder_count"], 2)
        self.assertEqual(r["extensions"], {"docx": 1, "xlsx": 1, "pdf": 1, "txt": 1})
        self.assertEqual(r["weight"]["bytes_by_folder"]["Tesis"], 2000)
        self.assertIsNone(r["relationships"]["internal_external_ratio"])
        self.assertEqual(r["relationships"]["contacts"], [])

    def test_file_months_use_both_dates(self):
        data = local_signals()
        for it in data["items"]:
            if it["id"] == "Tesis/capitulo_tesis.docx":
                it["modified"] = "2026-08-01T10:00:00"
        _, r, _ = self.run_agg(data)
        self.assertEqual(self.tokens(r)["tesis"]["months_active"], 4)

    def test_counts_and_sensitive_zone_role_signal(self):
        data = local_signals()
        data["items"].append(item("Docencia/Estudiantes", "folder", "Estudiantes", "Docencia", None, True,
                                  noise="sensitive_zone"))
        data["items"].append(item("Iglesia", "folder", "Iglesia", "", None, True, noise="sensitive_zone"))
        _, r, _ = self.run_agg(data)
        self.assertEqual((r["grouping"]["files"], r["grouping"]["messages"]), (5, 0))
        self.assertIn({"path": "Docencia/Estudiantes", "kind": "third_party"}, r["sensitive_zones"])
        self.assertIn({"path": agg.zone_hash("Iglesia"), "kind": "excluded_personal"}, r["sensitive_zones"])
        self.assertNotIn("iglesia", json.dumps(r).lower())  # the category is never named
        zone = [s for s in r["role_signals"] if s["kind"] == "sensitive_zone"]
        self.assertEqual(zone, [{"kind": "sensitive_zone", "value": "Estudiantes", "level": "N0"}])

    # tokenizer

    def test_local_revisited_file_is_a_second_interest_signal(self):
        f = lambda id_, created, modified: item(  # noqa: E731
            id_, "file", id_, "Hobbies", "modified", True, created, ext=id_.rsplit(".", 1)[-1], size=10,
            modified=f"{modified}T10:00:00-05:00")
        data = {"environment": "local-Documentos", "env_type": "local",
                "window": {"from": "2025-12-01", "to": "2026-11-28"}, "items": [
                    f("fotografia_paisajes.jpg", "2026-03-02", "2026-03-02"),
                    f("fotografia_retratos.docx", "2026-04-10", "2026-08-20"),
                    f("guitarra_acordes.docx", "2026-05-01", "2026-09-01")]}
        code, r, _ = self.run_agg(data)
        self.assertEqual(code, 0)
        topics = {t["topic"]: t for t in r["topics"]}
        self.assertEqual(topics["fotografia"]["signal_types"], ["own_file", "revisited"])
        self.assertEqual(topics["fotografia"]["months_active"], 3)
        # One file never gives two types: a single revisited file is one signal only.
        self.assertEqual(topics["guitarra"]["signal_types"], ["revisited"])

    def test_tokenizer(self):
        self.assertEqual(agg.tokenize("Informe Final 2026-03-14 Cálculo MAT-101 de la sesión"),
                         ["informe", "calculo", "mat101", "sesion"])
        self.assertEqual(agg.tokenize("Reunión dic 2025"), ["reunion", "dic"])
        self.assertEqual(agg.tokenize("IMG_1234 Screenshot 12"), [])
        self.assertEqual(agg.pattern_of("Re: Acta reunión 14 de marzo.docx"), "acta reunion # de #")

    # errors

    def test_invalid_json_exits_1(self):
        code, _, err = self.run_agg(None, raw="{not json")
        self.assertEqual(code, 1)
        self.assertIn("invalid JSON", err)

    def test_missing_required_field_exits_1(self):
        data = email_signals()
        del data["env_type"]
        code, _, err = self.run_agg(data)
        self.assertEqual(code, 1)
        self.assertIn("env_type", err)
        data = email_signals()
        del data["items"][2]["by_user"]
        code, _, err = self.run_agg(data)
        self.assertEqual(code, 1)
        self.assertIn("by_user", err)


if __name__ == "__main__":
    unittest.main()
