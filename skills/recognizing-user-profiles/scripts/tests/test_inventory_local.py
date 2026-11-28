"""Tests for inventory_local.py. Run from the skill folder:

    python -m unittest discover -s scripts/tests -v
"""

from __future__ import annotations

import builtins
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent
SKILL = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))

import inventory_local as inv  # noqa: E402

DAY = 86400


def write(path: Path, text: str = "x", age_days: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if age_days is not None:
        ts = time.time() - age_days * DAY
        os.utime(path, (ts, ts))
    return path


def example_signals() -> dict:
    text = (SKILL / "references" / "profile-dimensions.md").read_text(encoding="utf-8")
    return json.loads(re.search(r"```json\n(.*?)```", text, re.S).group(1))


class InventoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "Documentos"
        self.out = self.tmp / "out" / "signals.json"
        self.out.parent.mkdir()
        r = self.root
        write(r / "loose.txt")
        write(r / "Tesis" / "informe.docx", "draft one")
        write(r / "Tesis" / "informe_v2.docx", "draft two")
        write(r / "Tesis" / "cap1" / "borrador.txt")
        write(r / "Proyecto" / "app.py", "print('hi')")
        write(r / "Proyecto" / "node_modules" / "pkg" / "index.js")
        write(r / "Downloads" / "setup.exe")
        write(r / "Downloads" / "paper.pdf")
        write(r / "Docencia" / "Notas" / "lista.xlsx")
        write(r / "OneDrive" / "x.docx")
        write(r / "A" / "readme.txt", "same")
        write(r / "B" / "readme.txt", "same")
        write(r / "debug.log")
        write(r / "old.txt", age_days=3 * 365)
        write(r / "profiles" / "profile-local-Documentos.md")
        self.secret = write(r / "secret.txt", "do not read")
        os.chmod(self.secret, 0)

    def tearDown(self):
        for dirpath, dirnames, filenames in os.walk(self.tmp):
            for name in dirnames + filenames:
                try:
                    os.chmod(os.path.join(dirpath, name), 0o777)
                except OSError:
                    pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_inventory(self, *extra: str) -> tuple[int, dict, list[str]]:
        """Run main() in-process and record every attempt to open a file inside the tree."""
        opened: list[str] = []
        real_open = builtins.open
        root = str(self.root.resolve())

        def guarded_open(file, *args, **kwargs):
            if isinstance(file, (str, os.PathLike)) and os.path.abspath(os.fspath(file)).startswith(root):
                opened.append(os.fspath(file))
            return real_open(file, *args, **kwargs)

        argv = [str(self.root), "--environment", "local-Documentos", "--out", str(self.out), *extra]
        with mock.patch.object(builtins, "open", guarded_open), mock.patch.object(io, "open", guarded_open):
            code = inv.main(argv)
        data = json.loads(self.out.read_text(encoding="utf-8")) if self.out.exists() else {}
        return code, data, opened

    def items(self, data: dict) -> dict[str, dict]:
        return {it["id"]: it for it in data["items"]}

    def test_schema_matches_profile_dimensions_example(self):
        code, data, _ = self.run_inventory("--exclude", "*.log")
        self.assertEqual(code, 0)
        example = example_signals()
        for key in example:
            self.assertIn(key, data)
        self.assertEqual(data["env_type"], "local")
        self.assertIsInstance(data["sampled"], bool)
        self.assertIsInstance(data["errors"], list)
        reference = example["items"][1]
        for it in data["items"]:
            for key, value in reference.items():
                self.assertIn(key, it, f"{it['id']} lacks {key}")
                if it[key] is not None and value is not None and key != "path":
                    self.assertIsInstance(it[key], type(value), f"{it['id']}.{key}")
            self.assertIsInstance(it["path"], str)
            self.assertIn(it["kind"], {"file", "folder"})

    def test_folders_have_depth_and_direct_files(self):
        _, data, _ = self.run_inventory()
        items = self.items(data)
        self.assertEqual(items["."]["depth"], 0)
        self.assertEqual(items["Tesis"]["depth"], 1)
        self.assertEqual(items["Tesis"]["direct_files"], 2)
        self.assertEqual(items["Tesis/cap1"]["depth"], 2)
        self.assertIsNone(items["Tesis"]["action"])

    def test_noise_is_marked_not_listed(self):
        _, data, _ = self.run_inventory()
        items = self.items(data)
        self.assertEqual(items["Proyecto/node_modules"]["noise"], "system_folder")
        self.assertFalse(any(i.startswith("Proyecto/node_modules/") for i in items))
        self.assertEqual(items["Downloads/setup.exe"]["noise"], "installer")
        self.assertEqual(items["OneDrive"]["noise"], "cloud_synced")
        self.assertNotIn("OneDrive/x.docx", items)
        self.assertEqual(items["Docencia/Notas"]["noise"], "sensitive_zone")
        self.assertNotIn("Docencia/Notas/lista.xlsx", items)
        self.assertIsNone(items["Proyecto/app.py"]["noise"])

    def test_duplicates_keep_one_copy(self):
        _, data, _ = self.run_inventory()
        items = self.items(data)
        marks = sorted([items["A/readme.txt"]["noise"], items["B/readme.txt"]["noise"]], key=str)
        self.assertEqual(marks, [None, "duplicate"])

    def test_versions(self):
        _, data, _ = self.run_inventory()
        items = self.items(data)
        self.assertEqual(items["Tesis/informe_v2.docx"]["version_of"], "informe.docx")
        self.assertIsNone(items["Tesis/informe.docx"]["version_of"])
        for name, base in [
            ("informe_final.docx", "informe.docx"),
            ("informe final final.docx", "informe.docx"),
            ("informe - copia.docx", "informe.docx"),
            ("informe (3).docx", "informe.docx"),
            ("Copy of informe.docx", "informe.docx"),
            ("cov2.txt", None),
            ("final.pdf", None),
        ]:
            self.assertEqual(inv.version_of(name), base, name)

    def test_ownership(self):
        _, data, _ = self.run_inventory()
        items = self.items(data)
        self.assertFalse(items["Downloads/paper.pdf"]["by_user"])
        self.assertEqual(items["Downloads/paper.pdf"]["action"], "received")
        self.assertTrue(items["Proyecto/app.py"]["by_user"])
        self.assertIn(items["Proyecto/app.py"]["action"], {"created", "modified"})
        self.assertFalse(items["Downloads"]["by_user"])

    def test_old_file_outside_window(self):
        _, data, _ = self.run_inventory()
        items = self.items(data)
        if inv.birth_time(os.lstat(self.root / "old.txt")) is None:
            self.assertNotIn("old.txt", items)
        else:
            # Created now with an old modification date: a copied-in file.
            self.assertEqual(items["old.txt"]["action"], "received")
            self.assertFalse(items["old.txt"]["by_user"])

    def test_unreadable_file_is_listed_and_no_content_is_read(self):
        code, data, opened = self.run_inventory()
        self.assertEqual(code, 0)
        self.assertIn("secret.txt", self.items(data))
        self.assertEqual(opened, [], f"files were opened: {opened}")
        self.assertNotIn("do not read", self.out.read_text(encoding="utf-8"))

    def test_profiles_folder_and_exclude(self):
        _, data, _ = self.run_inventory("--exclude", "*.log")
        items = self.items(data)
        self.assertFalse(any(i == "profiles" or i.startswith("profiles/") for i in items))
        self.assertNotIn("debug.log", items)

    def test_writes_only_the_out_file(self):
        before = sorted(p for p in self.tmp.rglob("*"))
        self.run_inventory()
        after = sorted(p for p in self.tmp.rglob("*"))
        self.assertEqual(set(after) - set(before), {self.out})

    def test_sampling(self):
        _, data, _ = self.run_inventory("--max-items", "3")
        files = [it for it in data["items"] if it["kind"] == "file"]
        folders = [it for it in data["items"] if it["kind"] == "folder"]
        self.assertTrue(data["sampled"])
        self.assertLessEqual(len(files), 3)
        self.assertIn("Tesis/cap1", {f["id"] for f in folders})

    def test_vanished_file_is_logged(self):
        real = inv.lstat

        def flaky(path):
            if path.endswith("loose.txt"):
                raise FileNotFoundError(2, "No such file", path)
            return real(path)

        with mock.patch.object(inv, "lstat", flaky):
            code, data, _ = self.run_inventory()
        self.assertEqual(code, 0)
        self.assertIn({"path": "loose.txt", "type": "vanished"},
                      [{k: e[k] for k in ("path", "type")} for e in data["errors"]])

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                     "folder permissions cannot be denied here")
    def test_permission_denied_folder(self):
        locked = self.root / "Locked"
        write(locked / "a.txt")
        os.chmod(locked, 0)
        code, data, _ = self.run_inventory()
        self.assertEqual(code, 0)
        self.assertIn("permission_denied", {e["type"] for e in data["errors"] if e["path"] == "Locked"})

    def test_symlink_loop_is_not_followed(self):
        try:
            os.symlink(self.root, self.root / "loop", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("cannot create symbolic links here")
        code, data, _ = self.run_inventory()
        self.assertEqual(code, 0)
        self.assertIn("link_not_followed", {e["type"] for e in data["errors"] if e["path"] == "loop"})

    def test_reads_defaults_and_rules(self):
        defaults = json.loads((SCRIPTS / "defaults.json").read_text(encoding="utf-8"))
        write(self.root / "Iglesia" / "boletin.pdf")  # a term from excluded_topics, not sensitive_zone_terms
        _, data, _ = self.run_inventory()
        expected = inv.months_before(inv.date.today(), defaults["local"]["files_window_months"]).isoformat()
        self.assertEqual(data["window"]["from"], expected)
        items = self.items(data)
        self.assertEqual(items["Iglesia"]["noise"], "sensitive_zone")
        self.assertNotIn("Iglesia/boletin.pdf", items)

    def test_bulk_copied_folder_counts_as_own(self):
        moved = self.root / "Backup" / "Proyecto antiguo"
        for i in range(25):
            write(moved / f"doc_{i:02d}.docx", f"v{i}", age_days=200 + i)
        _, data, _ = self.run_inventory()
        items = self.items(data)
        sample = items.get("Backup/Proyecto antiguo/doc_00.docx")
        if inv.birth_time(os.lstat(moved / "doc_00.docx")) is None:
            self.skipTest("this file system keeps no creation dates")
        self.assertTrue(sample["by_user"])
        self.assertTrue(sample["migrated"])
        self.assertEqual(sample["action"], "modified")
        self.assertFalse(items["Downloads/paper.pdf"]["by_user"])  # Downloads never migrates

    def test_build_folder_is_noise_only_in_a_software_project(self):
        write(self.root / "Arquitectura" / "build" / "plano.dwg")
        write(self.root / "Codigo" / "package.json", "{}")
        write(self.root / "Codigo" / "build" / "bundle.js")
        write(self.root / "Windows" / "notas_viaje.txt")
        _, data, _ = self.run_inventory()
        items = self.items(data)
        self.assertIsNone(items["Arquitectura/build"]["noise"])
        self.assertIn("Arquitectura/build/plano.dwg", items)
        self.assertEqual(items["Codigo/build"]["noise"], "system_folder")
        self.assertIsNone(items["Windows"]["noise"])  # only a drive's own Windows folder is noise

    def test_rules_without_terms_exit_1(self):
        empty = self.tmp / "rules.json"
        empty.write_text(json.dumps({"version": 1, "rules": []}), encoding="utf-8")
        with mock.patch("sys.stderr", io.StringIO()):
            code = inv.main([str(self.root), "--out", str(self.out), "--rules", str(empty)])
        self.assertEqual(code, 1)
        self.assertFalse(self.out.exists())

    def test_exit_codes(self):
        self.assertEqual(inv.main([str(self.tmp / "missing"), "--out", str(self.out)]), 1)
        self.assertEqual(inv.main([str(self.root), "--out", str(self.out.parent)]), 2)


if __name__ == "__main__":
    unittest.main()
