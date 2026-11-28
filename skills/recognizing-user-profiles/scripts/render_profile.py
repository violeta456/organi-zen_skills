#!/usr/bin/env python3
"""Turn candidates into a profile draft and a diff, and write the profile once the person confirms.

Formats come from references/profile-schema.md. Section names and columns are read from
assets/profile-template.md, so the template stays the single source of the layout.

Draft mode (never touches profiles/):
  python render_profile.py draft candidates-<environment>.json [--aggregate signals-<environment>.aggregate.json]
                           [--profile profiles/profile-<environment>.md] [--profile-type mixed] [--language es]
                           [--out-dir DIR]
  Writes <out-dir>/profile-<environment>.draft.md, and with --profile also <out-dir>/profile-<environment>.diff.md.
  Cells the scripts cannot know are written as "—" for Claude and the person to fill.

Write mode (run only after the person confirms the draft):
  python render_profile.py write profile-<environment>.draft.md --profile profiles/profile-<environment>.md
                           [--remove-working FILE ...]
  Moves the current profile to profiles/history/profile-<environment>_YYYY-MM-DD.md (adding _2, _3 when
  the name is taken), writes the draft as the new profile, then deletes the listed working files.
  Refuses a draft that still holds the role placeholder, or whose environment does not match the profile name.

Exit codes: 0 finished, 1 invalid input or refused, 2 a file could not be written.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parent / "assets" / "profile-template.md"
ROLE_PLACEHOLDER = "Role to name from these signals"
EMPTY = "—"
WORKING_FILE = re.compile(r"^(signals-.+\.json|candidates-.+\.json|profile-.+\.(draft|diff)\.md)$")


class InputError(Exception):
    pass


# ---------- helpers ----------

def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text))
    return "".join(c for c in text if not unicodedata.combining(c)).lower().strip()


def cell(value) -> str:
    """One table cell: no pipes or line breaks, so a value can never break the table."""
    text = EMPTY if value in (None, "") else str(value)
    return re.sub(r"\s+", " ", text.replace("|", "/")).strip()


def strip_inactive(text: str) -> str:
    return re.sub(r"\s*\(inactive\)\s*$", "", text).strip()


def read_template() -> list[tuple[str, list[str]]]:
    sections, current = [], None
    for line in TEMPLATE.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
        elif current and line.startswith("|") and not set(line) <= set("|-: "):
            sections.append((current, [c.strip() for c in line.strip().strip("|").split("|")]))
            current = None
    if not sections:
        raise InputError(f"no sections found in {TEMPLATE}")
    return sections


def parse_profile(path: Path) -> tuple[dict, dict[str, list[dict]]]:
    """Frontmatter as a flat dict, and rows per section keyed by column header."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise InputError(f"cannot read profile {path}: {exc}")
    front: dict = {}
    body = text
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if m:
        body = text[m.end():]
        for line in m.group(1).splitlines():
            km = re.match(r"^\s*([A-Za-z_]+):\s*(.*)$", line)
            if km:
                front[km.group(1)] = km.group(2).strip()
    sections: dict[str, list[dict]] = {}
    current, header = None, None
    for line in body.splitlines():
        if line.startswith("## "):
            current, header = line[3:].strip(), None
            sections[current] = []
        elif current and line.strip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if header is None:
                header = cells
            elif not all(set(c) <= set("-: ") for c in cells):
                sections[current].append(dict(zip(header, cells)))
    return front, sections


def read_json(path: Path, what: str) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise InputError(f"cannot read {what} {path}: {exc}")
    if not isinstance(data, dict):
        raise InputError(f"{what} must be a JSON object")
    return data


# ---------- rows ----------

def period(c: dict) -> str:
    first, last = (c.get("first_seen") or "")[:7], (c.get("last_seen") or "")[:7]
    if not first:
        return EMPTY
    return f"{first} → {last}" if c.get("status") == "closed" and last else f"{first} →"


def row_for(section: str, c: dict) -> dict:
    value, signals, tag = c.get("value"), ", ".join(c.get("evidence") or []), c.get("tag")
    if section == "Identity":
        return {"Role": value, "Tag": tag}
    if section == "Projects / Courses":
        return {"Name": value, "Status": c.get("status") or "active", "Period": period(c), "Signals": signals,
                "Last seen": c.get("last_seen"), "Tag": tag}
    if section == "Focus areas":
        return {"Area": value, "Signals": signals, "Tag": tag}
    if section == "Interests":
        return {"Topic": value, "Type": c.get("type"), "Signals": signals, "Last seen": c.get("last_seen"), "Tag": tag}
    if section == "Key contacts":
        if value and "@" in value:
            return {"Institutional address": value, "Tag": tag}
        return {"Name or role": value, "Tag": tag}
    if section == "Responsibilities and rhythms":
        kind = c.get("type")
        return {"Task or calendar": value, "Period": "per term" if kind == "term" else kind, "Signals": signals,
                "Tag": tag}
    if section == "Organizing style":
        return {"Style": value, "Evidence": signals, "Tag": tag}
    return {"Tag": tag}


def zone_rows(aggregate: dict | None) -> list[dict]:
    if not aggregate:
        return []
    email = aggregate.get("env_type") == "email"
    rows = []
    for z in aggregate.get("sensitive_zones", []):
        if z.get("kind") == "excluded_personal":
            # Only a hash of the path: the profile must never name the category.
            rows.append({"Path or label": z["path"], "Data type": "excluded personal data"})
            continue
        place = f'Label "{z["path"]}"' if email else z["path"]
        kind = "third-party data: name the kind"
        rows.append({"Path or label": place, "Data type": kind})
    return rows


# ---------- draft ----------

class Draft:
    def __init__(self, candidates: dict, aggregate: dict | None, profile: Path | None, profile_type: str | None,
                 language: str | None):
        self.cand = candidates
        self.agg = aggregate
        self.layout = read_template()
        self.columns = dict(self.layout)
        self.front, self.rows = ({}, {}) if profile is None else parse_profile(profile)
        self.has_profile = profile is not None
        self.profile_type = profile_type
        self.language = language
        for section, _ in self.layout:
            self.rows.setdefault(section, [])
        self.diff: list[tuple[str, str, str]] = []

    def first(self, section: str, row: dict) -> str:
        return strip_inactive(row.get(self.columns[section][0], ""))

    def find(self, section: str, value: str) -> dict | None:
        key = norm(strip_inactive(value))
        for row in self.rows[section]:
            if norm(self.first(section, row)) == key:
                return row
            if section == "Key contacts" and norm(row.get("Institutional address", "")) == key:
                return row
        return None

    def apply(self) -> None:
        for c in self.cand.get("candidates", []):
            section = c.get("section")
            if section not in self.columns:
                continue
            if c.get("value") is None:
                self.add_clarification(section, c)
                continue
            existing = self.find(section, c["value"])
            change = c.get("change")
            if existing is None:
                self.rows[section].append(row_for(section, c))
                if self.has_profile:
                    self.diff.append(("added", f"{section} › {cell(c['value'])}", ", ".join(c.get("evidence") or [])))
            elif change in {"inactive", "closed", "changed"}:
                self.set_status(section, existing, c)
            elif c.get("last_seen") and existing.get("Last seen", "") < c["last_seen"]:
                existing["Last seen"] = c["last_seen"]
        known = {norm(r.get("Path or label", "")) for r in self.rows["Sensitive zones"]}
        for z in zone_rows(self.agg):
            if norm(z["Path or label"]) not in known:
                self.rows["Sensitive zones"].append(z)

    def add_clarification(self, section: str, c: dict) -> None:
        if not any(r.get("Tag") == c.get("tag") for r in self.rows[section]):
            self.rows[section].append({"Tag": c.get("tag")})

    def set_status(self, section: str, row: dict, c: dict) -> None:
        name, change, evidence = self.first(section, row), c["change"], ", ".join(c.get("evidence") or [])
        first_col = self.columns[section][0]
        if section == "Projects / Courses":
            old = row.get("Status", "")
            new = c.get("status") or ("active" if change == "changed" else change)
            row["Status"] = new
            if new == "closed" and c.get("last_seen") and row.get("Period", "").endswith("→"):
                row["Period"] = f"{row['Period']} {c['last_seen'][:7]}"
            if c.get("last_seen"):
                row["Last seen"] = max(row.get("Last seen", ""), c["last_seen"])
            label = new if change != "changed" else "changed"
            self.diff.append((label, f"{section} › {name}" + (f": {old} → {new}" if change == "changed" else ""),
                              evidence))
        elif change == "inactive":
            row[first_col] = f"{name} (inactive)"
            self.diff.append(("inactive", f"{section} › {name}", evidence))
        else:
            row[first_col] = name
            self.diff.append(("changed", f"{section} › {name}: inactive → active", evidence))

    def frontmatter(self) -> str:
        today = date.today().isoformat()
        window = (self.agg or {}).get("window") or {}
        env = self.cand.get("environment") or self.front.get("environment", "")
        env_type = (self.agg or {}).get("env_type") or self.front.get("env_type") or env.split("-", 1)[0]
        fields = [
            ("environment", env),
            ("env_type", env_type),
            ("profile_type", self.profile_type or self.front.get("profile_type") or "mixed"),
            ("language", self.language or self.front.get("language") or "en"),
            ("created", self.front.get("created") or today),
            ("updated", today),
        ]
        lines = ["---"] + [f"{k}: {v}" for k, v in fields]
        lines += ["window:", f"  from: {window.get('from', EMPTY)}", f"  to: {window.get('to', EMPTY)}"]
        lines += [f"rules_version: {self.cand.get('rules_version', EMPTY)}", "---"]
        return "\n".join(lines)

    def markdown(self) -> str:
        env = self.cand.get("environment") or self.front.get("environment", "")
        out = [self.frontmatter(), "", f"# Profile: {env}", ""]
        for section, columns in self.layout:
            out += [f"## {section}", "", "| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
            for row in self.rows[section]:
                out.append("| " + " | ".join(cell(row.get(col)) for col in columns) + " |")
            out.append("")
        return "\n".join(out)

    def diff_markdown(self) -> str:
        lines = ["| Change | Line | Evidence |", "|---|---|---|"]
        lines += [f"| {cell(a)} | {cell(b)} | {cell(c)} |" for a, b, c in self.diff]
        return "\n".join(lines) + "\n"


# ---------- write ----------

def history_path(profile: Path, updated: str) -> Path:
    stem = profile.stem
    day = updated if re.fullmatch(r"\d{4}-\d{2}-\d{2}", updated or "") else date.today().isoformat()
    base = profile.parent / "history" / f"{stem}_{day}.md"
    n = 2
    candidate = base
    while candidate.exists():
        candidate = base.with_name(f"{stem}_{day}_{n}.md")
        n += 1
    return candidate


def write(draft_path: Path, profile: Path, remove: list[str]) -> int:
    try:
        text = draft_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"error: cannot read draft {draft_path}: {exc}", file=sys.stderr)
        return 1
    if ROLE_PLACEHOLDER in text:
        print(f"error: the draft still says '{ROLE_PLACEHOLDER}'. Name the role or remove that row first.",
              file=sys.stderr)
        return 1
    env = re.search(r"^environment:\s*(.+)$", text, re.M)
    if not env or profile.name != f"profile-{env.group(1).strip()}.md":
        print(f"error: the draft's environment does not match {profile.name}", file=sys.stderr)
        return 1
    bad = [f for f in remove if not WORKING_FILE.match(Path(f).name)]
    if bad:
        print(f"error: refusing to delete files that are not working files: {', '.join(bad)}", file=sys.stderr)
        return 1
    archived = None
    try:
        if profile.exists():
            front, _ = parse_profile(profile)
            archived = history_path(profile, front.get("updated", ""))
            archived.parent.mkdir(parents=True, exist_ok=True)
            os.replace(profile, archived)
        profile.parent.mkdir(parents=True, exist_ok=True)
        profile.write_text(text, encoding="utf-8")
    except (OSError, InputError) as exc:
        print(f"error: cannot write the profile: {exc}", file=sys.stderr)
        return 2
    removed = []
    for f in remove:
        try:
            Path(f).unlink()
            removed.append(f)
        except FileNotFoundError:
            pass
        except OSError as exc:
            print(f"warning: could not delete {f}: {exc}", file=sys.stderr)
    print(f"profile written: {profile}" + (f"; previous version moved to {archived}" if archived else "")
          + (f"; deleted {len(removed)} working files" if removed else ""), file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("draft", help="build a draft and a diff; never touches profiles/")
    d.add_argument("candidates")
    d.add_argument("--aggregate")
    d.add_argument("--profile")
    d.add_argument("--profile-type", choices=["work", "education", "personal", "mixed"])
    d.add_argument("--language")
    d.add_argument("--out-dir")
    w = sub.add_parser("write", help="write a confirmed draft as the profile, keeping history")
    w.add_argument("draft")
    w.add_argument("--profile", required=True)
    w.add_argument("--remove-working", nargs="*", default=[], metavar="FILE")
    args = ap.parse_args(argv)

    if args.mode == "write":
        return write(Path(args.draft), Path(args.profile), args.remove_working)

    try:
        cand = read_json(Path(args.candidates), "candidates")
        agg = read_json(Path(args.aggregate), "aggregate") if args.aggregate else None
        draft = Draft(cand, agg, Path(args.profile) if args.profile else None, args.profile_type, args.language)
        draft.apply()
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    env = cand.get("environment") or "environment"
    out_dir = Path(args.out_dir) if args.out_dir else Path(args.candidates).resolve().parent
    if args.profile and out_dir.resolve() == Path(args.profile).resolve().parent:
        print("error: --out-dir must not be the profiles/ folder; drafts never go there", file=sys.stderr)
        return 1
    draft_path = out_dir / f"profile-{env}.draft.md"
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        draft_path.write_text(draft.markdown(), encoding="utf-8")
        if args.profile:
            (out_dir / f"profile-{env}.diff.md").write_text(draft.diff_markdown(), encoding="utf-8")
    except OSError as exc:
        print(f"error: cannot write the draft: {exc}", file=sys.stderr)
        return 2
    print(f"draft: {draft_path}" + (f"; {len(draft.diff)} changes in the diff" if args.profile else ""),
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
