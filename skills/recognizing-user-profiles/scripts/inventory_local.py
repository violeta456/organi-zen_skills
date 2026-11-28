#!/usr/bin/env python3
"""Inventory a local folder into signals-<environment>.json, using metadata only.

The output follows the schema in references/profile-dimensions.md. The signals and the
noise come from references/signals-local.md. Sensitive zones follow references/privacy.md.

The script reads only the file system's own metadata: names, sizes, dates and attributes.
It never opens a file. It never reads EXIF data or download source URLs, and it does not
follow links. The only file it writes is the --out file.

Usage:
  python inventory_local.py <folder> [--environment local-<name>] [--out signals-<environment>.json]
                            [--months N] [--max-items N] [--exclude PATTERN ...]
                            [--defaults defaults.json] [--rules ../assets/rules.json]

--months and --max-items default to local.files_window_months and local.max_items in
scripts/defaults.json. Copied-in files that share a creation day, at least local.migration_min_files
of them, are treated as a moved collection of the person's own files (`migrated: true`). Sensitive zones are folders whose name contains a term from
`sensitive_zone_terms` or `excluded_topics` in assets/rules.json.

Exit codes: 0 finished, 1 folder missing or defaults/rules unreadable, 2 output could not be written.
"""

from __future__ import annotations

import argparse
import calendar
import errno
import fnmatch
import json
import os
import random
import re
import stat
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from textnorm import matches, term_set  # noqa: E402

# Defaults. Change them here.
HERE = Path(__file__).resolve().parent
DEFAULTS_FILE = HERE / "defaults.json"              # local.files_window_months, local.max_items
RULES_FILE = HERE.parent / "assets" / "rules.json"  # sensitive_zone_terms, excluded_topics
SAME_SAVE_SECONDS = 60       # Modified within this many seconds of creation counts as "created".
CLOCK_TOLERANCE_SECONDS = 2  # Below this gap, modified is not earlier than created.
SAMPLE_SEED = 0              # A fixed seed makes sampling reproducible.

NOISE_DIRS = {
    # Development artifacts
    "node_modules", ".git", ".svn", ".hg", "__pycache__", ".venv", "venv", ".tox",
    ".mypy_cache", ".pytest_cache", ".idea", ".vscode",
    # Windows
    "appdata", "$recycle.bin", "system volume information",
    # macOS
    ".trash", ".spotlight-v100", ".fseventsd",
    # Linux
    ".cache", ".config", ".local", "snap",
}
NOISE_DIR_SUFFIXES = (".app", ".photoslibrary")
# Build output is noise only next to a software project marker; a "build" folder of an architect is work.
BUILD_DIRS = {"build", "dist", "target"}
PROJECT_MARKERS = ("package.json", "pyproject.toml", "setup.py", "pom.xml", "build.gradle", "Cargo.toml",
                   "Makefile", "CMakeLists.txt", ".git")
# System folders are noise only at the top of a drive, not when a user names a folder "Windows".
DRIVE_ROOT_DIRS = {"windows", "program files", "program files (x86)", "programdata"}
SYNC_NAMES = {"onedrive", "dropbox", "google drive", "my drive", "icloud drive", "iclouddrive"}
SYNC_PREFIXES = ("onedrive - ",)
SYNC_MARKERS = (".dropbox", ".dropbox.cache", ".tmp.drivedownload")
RECEIVED_DIRS = {"downloads", "descargas"}
TEMP_NAMES = {"thumbs.db", "desktop.ini", ".ds_store", ".localized"}
TEMP_PREFIXES = ("~$", ".~lock", "._")
TEMP_EXTS = {"tmp", "temp", "part", "crdownload"}
INSTALLER_EXTS = {"exe", "msi", "dmg", "pkg", "deb", "iso"}

ARCHIVE_RE = re.compile(r"^(.+?)\.(zip|rar|7z|tgz|tar\.gz|tar)$", re.I)
VERSION_PREFIX = re.compile(r"^(?:copy of|copia de)\s+", re.I)
VERSION_SUFFIX = re.compile(r"(?:[\s_\-]+(?:v\d+|final|copy|copia)|\s*\(\d+\))+$", re.I)

HIDDEN_ATTRS = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0x2) | getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 0x4)
REPARSE_ATTR = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def lstat(path: str) -> os.stat_result:
    """Stat without following links. Tests replace this function to simulate errors."""
    return os.lstat(path)


def iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


def months_before(day: date, months: int) -> date:
    year_shift, month_index = divmod(day.month - 1 - months, 12)
    year, month = day.year + year_shift, month_index + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def birth_time(st: os.stat_result) -> float | None:
    """Creation time, or None where the platform does not keep it (most Linux systems)."""
    if hasattr(st, "st_birthtime"):
        return st.st_birthtime
    if os.name == "nt":
        return st.st_ctime
    return None


def attrs(st: os.stat_result) -> int:
    return getattr(st, "st_file_attributes", 0)


def is_link(st: os.stat_result) -> bool:
    return stat.S_ISLNK(st.st_mode) or bool(attrs(st) & REPARSE_ATTR)


def is_hidden(name: str, st: os.stat_result) -> bool:
    return name.startswith(".") or bool(attrs(st) & HIDDEN_ATTRS)


def extension(name: str) -> str | None:
    if "." not in name.lstrip("."):
        return None
    return name.rsplit(".", 1)[-1].lower() or None


def tokens(name: str) -> set[str]:
    text = unicodedata.normalize("NFKD", name)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return {t for t in re.split(r"[^a-z0-9]+", text) if t}


def name_key(name: str) -> str:
    return "".join(tokens_list(name))


def tokens_list(name: str) -> list[str]:
    text = unicodedata.normalize("NFKD", name)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return [t for t in re.split(r"[^a-z0-9]+", text) if t]


def version_of(name: str) -> str | None:
    """Base name a file is a version of (informe_v2.docx -> informe.docx), or None."""
    ext = extension(name)
    stem = name[: -(len(ext) + 1)] if ext else name
    base = VERSION_SUFFIX.sub("", VERSION_PREFIX.sub("", stem)).strip(" _-")
    if not base or base == stem:
        return None
    return f"{base}.{ext}" if ext else base


def error_type(exc: OSError) -> str:
    if isinstance(exc, PermissionError):
        return "permission_denied"
    if isinstance(exc, FileNotFoundError):
        return "vanished"
    if exc.errno == errno.ENAMETOOLONG or getattr(exc, "winerror", None) == 206:
        return "path_too_long"
    if exc.errno == errno.ELOOP:
        return "loop"
    return "os_error"


def is_synced(name: str, abspath: str) -> bool:
    low = name.lower()
    if low in SYNC_NAMES or low.startswith(SYNC_PREFIXES):
        return True
    return any(os.path.lexists(os.path.join(abspath, m)) for m in SYNC_MARKERS)


def dir_noise(name: str, rel: str, depth: int, abspath: str, st: os.stat_result,
              sensitive: set[str], root_is_drive: bool = False) -> str | None:
    low = name.lower()
    if low in NOISE_DIRS or low.endswith(NOISE_DIR_SUFFIXES) or rel.lower().endswith("library/caches"):
        return "system_folder"
    if low in BUILD_DIRS and any(os.path.lexists(os.path.join(os.path.dirname(abspath), m)) for m in PROJECT_MARKERS):
        return "system_folder"
    if low in DRIVE_ROOT_DIRS and depth == 1 and root_is_drive:
        return "system_folder"
    if depth == 1 and low == "library" and os.path.isdir(os.path.join(abspath, "Application Support")):
        return "system_folder"
    if is_hidden(name, st):
        return "system_folder"
    if is_synced(name, abspath):
        return "cloud_synced"
    if any(matches(w, sensitive) for w in tokens(name)):
        return "sensitive_zone"
    return None


def file_noise(name: str, st: os.stat_result) -> str | None:
    low, ext = name.lower(), extension(name)
    if low in TEMP_NAMES or low.startswith(TEMP_PREFIXES) or ext in TEMP_EXTS:
        return "temp_file"
    if ext in INSTALLER_EXTS:
        return "installer"
    if is_hidden(name, st):
        return "hidden"
    return None


def ownership(st: os.stat_result, received: bool) -> tuple[bool, str]:
    """by_user and action, from location and dates (references/signals-local.md)."""
    created, modified = birth_time(st), st.st_mtime
    if received:
        edited = created is not None and modified > created + SAME_SAVE_SECONDS
        return False, "modified" if edited else "received"
    if created is not None and modified < created - CLOCK_TOLERANCE_SECONDS:
        return False, "received"  # copied in: keeps an older modification date
    if created is not None and modified - created <= SAME_SAVE_SECONDS:
        return True, "created"
    return True, "modified"


def base_item(rel: str, kind: str, name: str, parent: str, st: os.stat_result | None) -> dict:
    return {
        "id": rel,
        "kind": kind,
        "name": name,
        "path": parent,
        "ext": None,
        "created": iso(birth_time(st)) if st else None,
        "modified": iso(st.st_mtime) if st else None,
        "by_user": True,
        "action": None,
        "counterparts": [],
        "thread_id": None,
        "size_bytes": None,
        "noise": None,
    }


class Inventory:
    def __init__(self, root: Path, out: Path, months: int, excludes: list[str], sensitive: set[str]):
        self.root = root
        self.out = out.resolve()
        self.excludes = excludes
        self.sensitive = sensitive
        self.today = date.today()
        self.window_from = months_before(self.today, months)
        self.window_start = datetime.combine(self.window_from, datetime.min.time()).timestamp()
        self.folders: list[dict] = []
        self.files: list[dict] = []
        self.errors: list[dict] = []
        self.excluded = 0
        self.visited: set[tuple[int, int]] = set()
        self.root_is_drive = root.parent == root
        self.archive_stems: set[str] = set()

    def error(self, rel: str, kind: str, detail: str) -> None:
        self.errors.append({"path": rel or ".", "type": kind, "detail": detail})

    def is_excluded(self, rel: str, name: str) -> bool:
        return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(name, p) for p in self.excludes)

    def run(self) -> None:
        st = lstat(str(self.root))
        root_item = base_item(".", "folder", self.root.name, "", st)
        root_item["depth"] = 0
        if is_synced(self.root.name, str(self.root)):
            root_item["noise"] = "cloud_synced"
            self.error(".", "cloud_synced_root", "the profiled folder is synced with a cloud account")
        self.walk(str(self.root), "", 0, root_item, received=self.root.name.lower() in RECEIVED_DIRS)

    def walk(self, abspath: str, rel: str, depth: int, item: dict, received: bool) -> None:
        self.folders.append(item)
        try:
            st = lstat(abspath)
            key = (st.st_dev, st.st_ino)
            if st.st_ino and key in self.visited:
                self.error(rel, "loop", "folder already visited")
                item["direct_files"] = None
                return
            self.visited.add(key)
            entries = sorted(os.scandir(abspath), key=lambda e: e.name)
        except OSError as exc:
            self.error(rel, error_type(exc), str(exc))
            item["direct_files"] = None
            return

        direct_files, direct_bytes = 0, 0
        for entry in entries:
            child_rel = f"{rel}/{entry.name}" if rel else entry.name
            if self.is_excluded(child_rel, entry.name):
                self.excluded += 1
                continue
            if depth == 0 and entry.name == "profiles":
                continue  # the skill never profiles its own output
            try:
                cst = lstat(entry.path)
            except OSError as exc:
                self.error(child_rel, error_type(exc), str(exc))
                continue
            if is_link(cst):
                self.error(child_rel, "link_not_followed", "symbolic link or junction")
                continue
            if stat.S_ISDIR(cst.st_mode):
                self.folder(entry.name, entry.path, child_rel, rel, depth + 1, cst, received)
            elif stat.S_ISREG(cst.st_mode):
                if os.path.normcase(os.path.abspath(entry.path)) == os.path.normcase(str(self.out)):
                    continue
                archive = ARCHIVE_RE.match(entry.name)
                if archive:
                    self.archive_stems.add(name_key(archive.group(1)))
                direct_files += 1
                direct_bytes += cst.st_size
                self.file(entry.name, child_rel, rel, cst, received)
        item["direct_files"] = direct_files
        item["size_bytes"] = direct_bytes

    def folder(self, name: str, abspath: str, rel: str, parent: str, depth: int,
               st: os.stat_result, received: bool) -> None:
        received = received or name.lower() in RECEIVED_DIRS
        item = base_item(rel, "folder", name, parent, st)
        item["depth"] = depth
        item["by_user"] = not received
        noise = dir_noise(name, rel, depth, abspath, st, self.sensitive, self.root_is_drive)
        if noise:
            item["noise"] = noise
            item["direct_files"] = None  # noise folders are counted, never listed
            self.folders.append(item)
            return
        self.walk(abspath, rel, depth, item, received)

    def file(self, name: str, rel: str, parent: str, st: os.stat_result, received: bool) -> None:
        latest = max(st.st_mtime, birth_time(st) or st.st_mtime)
        if latest < self.window_start:
            return  # older files count toward folder totals only
        item = base_item(rel, "file", name, parent, st)
        item["ext"] = extension(name)
        item["by_user"], item["action"] = ownership(st, received)
        item["size_bytes"] = st.st_size
        item["noise"] = file_noise(name, st)
        item["version_of"] = version_of(name)
        item["migrated"] = False
        self.files.append(item)

    def mark_migrations(self, min_files: int) -> int:
        """Files copied in on the same day, in bulk and outside Downloads, are a moved collection.

        A new computer or a restored backup gives every file a fresh creation date and keeps its old
        modification date, so all of them would look received. Treat them as the person's own.
        """
        received_root = self.root.name.lower() in RECEIVED_DIRS
        groups: dict[str, list[dict]] = {}
        for it in self.files:
            top = it["id"].split("/", 1)[0].lower() if "/" in it["id"] else ""
            if it["action"] != "received" or it["by_user"] or received_root or top in RECEIVED_DIRS:
                continue
            if it["created"]:
                groups.setdefault(it["created"][:10], []).append(it)
        moved = 0
        for same_day in groups.values():
            if len(same_day) >= min_files and not self.from_archive(same_day):
                for it in same_day:
                    it["by_user"], it["action"], it["migrated"] = True, "modified", True
                moved += len(same_day)
        return moved

    def from_archive(self, items: list[dict]) -> bool:
        """True when the files sit under a folder named like an archive seen anywhere in the tree.

        Unzipping a downloaded course pack also gives many files one creation day, but they were
        received, not moved from the person's own computer.
        """
        parents = [it["path"] for it in items]
        common = os.path.commonpath(parents) if all(parents) else ""
        folders = [f for f in common.replace("\\", "/").split("/") if f]
        return any(name_key(f) in self.archive_stems for f in folders)

    def mark_duplicates(self) -> None:
        groups: dict[tuple[str, int], list[dict]] = {}
        for it in self.files:
            if it["noise"] is None:
                groups.setdefault((it["name"].lower(), it["size_bytes"]), []).append(it)
        for same in groups.values():
            if len({it["path"] for it in same}) < 2:
                continue
            same.sort(key=lambda it: it["modified"] or "", reverse=True)
            for it in same[1:]:
                it["noise"] = "duplicate"

    def sample(self, max_items: int) -> bool:
        if len(self.files) <= max_items:
            return False
        groups: dict[str, list[dict]] = {}
        for it in self.files:
            groups.setdefault(it["id"].split("/", 1)[0] if "/" in it["id"] else "", []).append(it)
        total = len(self.files)
        shares = {g: max_items * len(v) / total for g, v in groups.items()}
        quota = {g: int(s) for g, s in shares.items()}
        for g in sorted(shares, key=lambda g: shares[g] - quota[g], reverse=True)[: max_items - sum(quota.values())]:
            quota[g] += 1
        rng = random.Random(SAMPLE_SEED)
        kept = []
        for g, items in sorted(groups.items()):
            kept.extend(rng.sample(items, quota[g]) if quota[g] < len(items) else items)
        self.files = sorted(kept, key=lambda it: it["id"])
        return True


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--environment", help="default: local-<folder name>")
    ap.add_argument("--out", help="default: signals-<environment>.json in the current folder")
    ap.add_argument("--months", type=int, help="default: local.files_window_months in defaults.json")
    ap.add_argument("--max-items", type=int, help="default: local.max_items in defaults.json")
    ap.add_argument("--defaults", default=str(DEFAULTS_FILE), help="default: scripts/defaults.json")
    ap.add_argument("--rules", default=str(RULES_FILE), help="default: ../assets/rules.json")
    ap.add_argument("--exclude", nargs="*", default=[], metavar="PATTERN",
                    help="glob matched against the relative path or the name; matches are skipped")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = Path(args.folder).resolve()
    if not root.is_dir():
        print(f"error: folder not found: {root}", file=sys.stderr)
        return 1
    env = args.environment or f"local-{root.name}"
    out = Path(args.out or f"signals-{env}.json")

    try:
        local = json.loads(Path(args.defaults).read_text(encoding="utf-8"))["local"]
        rules = json.loads(Path(args.rules).read_text(encoding="utf-8"))
        months = args.months if args.months is not None else int(local["files_window_months"])
        max_items = args.max_items if args.max_items is not None else int(local["max_items"])
        migration_min = int(local["migration_min_files"])
        sensitive = term_set(rules.get("sensitive_zone_terms", []) + rules.get("excluded_topics", []))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"error: cannot read defaults or rules: {exc}", file=sys.stderr)
        return 1
    if not sensitive:
        print("error: rules.json defines no sensitive_zone_terms or excluded_topics", file=sys.stderr)
        return 1

    inv = Inventory(root, out, months, args.exclude, sensitive)
    inv.run()
    inv.mark_migrations(migration_min)
    inv.mark_duplicates()
    sampled = inv.sample(max_items)

    data = {
        "environment": env,
        "env_type": "local",
        "collected_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "window": {"from": inv.window_from.isoformat(), "to": inv.today.isoformat()},
        "sampled": sampled,
        "items": inv.folders + inv.files,
        "errors": inv.errors,
    }
    try:
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
    except OSError as exc:
        print(f"error: cannot write {out}: {exc}", file=sys.stderr)
        return 2

    noise = sum(1 for it in data["items"] if it["noise"])
    print(f"{env}: {len(inv.folders)} folders, {len(inv.files)} files in window"
          f"{' (sampled)' if sampled else ''}, {noise} marked as noise, {inv.excluded} excluded, "
          f"{len(inv.errors)} errors -> {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
