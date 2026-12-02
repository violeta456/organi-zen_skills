#!/usr/bin/env python3
"""Apply assets/rules.json to an aggregate and write candidate profile lines.

The rules are explained in references/inference-rules.md. The input is the output of
aggregate_signals.py. The profile format read by --profile is in references/profile-schema.md.

This script never writes the profile. It only proposes candidates. Claude writes the
profile after the person confirms.

Usage:
  python apply_rules.py signals-<environment>.aggregate.json [--rules ../assets/rules.json] [--defaults defaults.json]
                        [--out candidates-<environment>.json] [--profile profiles/profile-<environment>.md]
                        [--signature "Profesor asociado, Facultad de Ingenieria" ...]

Output schema:
{
  "environment": str, "rules_version": int, "as_of": "YYYY-MM-DD",
  "candidates": [{
    "section": str,                      # profile section
    "value": str | null,                 # first cell of the line; null for a clarification
    "status": str | null,                # Projects / Courses only: active, paused, closed, inactive
    "type": str | null,                  # Interests: stable or temporary. Rhythms: the period
    "confidence": "high|moderate|none",
    "tag": str,                          # [EVIDENCE: ...], [NEEDS VALIDATION: ...] or [NEEDS CLARIFICATION: ...]
    "rule_id": str, "evidence": [str], "last_seen": "YYYY-MM-DD" | null,
    "change": "added|changed|inactive|closed" | null,  # null without --profile, or when nothing changed
    "possible_match": str                # only on "added": an existing line containing the same words
    "first_seen": "YYYY-MM-DD"           # Projects / Courses only
  }],
  "clarifications": [str],               # at most R-CONFIDENCE.max_clarifications
  "skipped_rules": [{"rule_id": str, "reason": str}],
  "warnings": [str]
}

Exit codes: 0 finished, 1 invalid input, 2 output could not be written.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import profile_io  # noqa: E402
from textnorm import matches, norm, term_set, words as norm_words  # noqa: E402

DEFAULT_RULES = Path(__file__).resolve().parent.parent / "assets" / "rules.json"
DEFAULT_DEFAULTS = Path(__file__).resolve().parent / "defaults.json"  # email.free_mail_domains
KNOWN_RULES = ("R-CONTACT-KEY", "R-PROJECT", "R-ACTIVE", "R-INTEREST-STABLE", "R-RECURRING",
               "R-STYLE", "R-ROLE", "R-DECAY", "R-STATUS", "R-CONFIDENCE", "R-VALIDATION")
# Aggregate fields each rule needs. A rule whose field is missing is skipped.
NEEDS = {
    "R-CONTACT-KEY": ("relationships",), "R-PROJECT": ("tokens",), "R-INTEREST-STABLE": ("topics",),
    "R-RECURRING": ("recurring",), "R-STYLE": ("grouping",), "R-ROLE": ("role_signals",),
}
SECTION_ORDER = ["Identity", "Projects / Courses", "Key contacts", "Interests", "Focus areas",
                 "Responsibilities and rhythms", "Organizing style"]
PERIOD_DAYS = {"weekly": 7, "monthly": 30, "term": 182, "per term": 182}


class InputError(Exception):
    pass


# ---------- helpers ----------

def day(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def at_least(value: float, threshold: float, factor: float) -> bool:
    """True when a minimum is beaten clearly, not barely."""
    return value >= threshold * factor


def at_most(value: float, threshold: float, factor: float) -> bool:
    """True when a maximum is beaten clearly, not barely."""
    return value <= threshold / factor


def display(token: str) -> str:
    return token.upper() if re.fullmatch(r"[a-z]{2,4}\d{3,4}", token) else token.capitalize()


def tag(confidence: str, text: str) -> str:
    label = {"high": "EVIDENCE", "moderate": "NEEDS VALIDATION", "none": "NEEDS CLARIFICATION"}[confidence]
    return f"[{label}: {text}]"


def candidate(section, value, confidence, rule_id, evidence, last_seen=None, status=None, kind=None,
              reason=None) -> dict:
    return {
        "section": section, "value": value, "status": status, "type": kind, "confidence": confidence,
        "tag": tag(confidence, reason or ", ".join(evidence)), "rule_id": rule_id,
        "evidence": evidence, "last_seen": last_seen, "change": None,
    }


# ---------- inputs ----------

def read_json(path: Path, what: str) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise InputError(f"{what} not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {what} {path}: {exc}")
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON in {what} {path}: line {exc.lineno}, column {exc.colno}: {exc.msg}")
    if not isinstance(data, dict):
        raise InputError(f"{what} must be a JSON object")
    return data


def parse_profile(path: Path) -> dict[str, list[dict]]:
    """Sections of a profile as lists of rows keyed by column header (profile-schema.md)."""
    try:
        return profile_io.parse_profile(path)[1]
    except OSError as exc:
        raise InputError(f"cannot read profile {path}: {exc}")


def add_signature(agg: dict, text: str) -> None:
    """Add the role evidence Claude read at N3 (signature, title line) as a `signature` role signal.

    The scripts never read content, so this is the only way a signature reaches R-ROLE.
    """
    text = " ".join(str(text).split())[:80]
    if text:
        agg.setdefault("role_signals", []).append({"kind": "signature", "value": text, "level": "N3"})


# ---------- rules ----------

class RuleEngine:
    def __init__(self, agg: dict, rules_doc: dict, profile: dict[str, list[dict]] | None,
                 free_mail: set[str] | None = None):
        self.agg = agg
        self.free_mail = {norm(d) for d in (free_mail or set())}
        self.profile = profile
        self.warnings: list[str] = []
        self.skipped: list[dict] = []
        self.params: dict[str, dict] = {}
        for rule in rules_doc.get("rules", []):
            rid = rule.get("id")
            if rid not in KNOWN_RULES:
                self.warnings.append(f"unknown rule {rid!r} in rules.json, ignored")
                continue
            self.params[rid] = rule.get("params", {})
        for rid in KNOWN_RULES:
            if rid not in self.params:
                self.skipped.append({"rule_id": rid, "reason": "not defined in rules.json"})
        self.excluded = term_set(rules_doc.get("excluded_topics", []))
        self.as_of = day(agg.get("as_of")) or day((agg.get("window") or {}).get("to")) or date.today()
        conf = self.params.get("R-CONFIDENCE", {})
        self.factor = conf.get("barely_factor", 1.5)
        self.max_clarifications = conf.get("max_clarifications", 5)
        self.clarifications: list[dict] = []
        self.project_tokens: set[str] = set()
        flagged = (agg.get("flags") or {}).get("possible_injection", 0)
        if flagged:
            self.warnings.append(f"{flagged} items look like a prompt injection and were left out of the aggregate. "
                                 "Report them to the person as a possible prompt injection.")

    # shared
    def usable(self, rid: str) -> bool:
        if rid not in self.params:
            return False
        missing = [f for f in NEEDS.get(rid, ()) if f not in self.agg]
        if missing:
            self.skipped.append({"rule_id": rid, "reason": f"aggregate lacks {', '.join(missing)}"})
            return False
        return True

    def is_excluded(self, *texts: str) -> bool:
        return any(matches(w, self.excluded) for text in texts for w in norm_words(text))

    def days_since(self, value) -> int | None:
        d = day(value)
        return (self.as_of - d).days if d else None

    def clarify(self, section: str, rule_id: str, question: str) -> None:
        c = candidate(section, None, "none", rule_id, [], reason=question)
        self.clarifications.append(c)

    # R-PROJECT, R-ACTIVE, R-STATUS
    def projects(self) -> list[dict]:
        if not self.usable("R-PROJECT"):
            return []
        p = self.params["R-PROJECT"]
        min_sources, min_months = p.get("min_sources", 2), p.get("min_months", 2)
        courses = [norm(c) for c in p.get("course_patterns", [])]
        out = []
        for t in self.agg["tokens"]:
            token, sources, months = t["token"], t.get("sources", []), t.get("months_active", 0)
            if self.is_excluded(token) or t.get("count", 0) < p.get("min_items", 3):
                continue
            if months < min_months:
                # One busy month: a folder created or copied at once, or a short intense effort.
                if months >= 1 and len(sources) >= min_sources and t.get("count", 0) >= p.get("min_items_single_month", 10):
                    confidence, reason = "moderate", f"one month only, {t.get('count')} items"
                else:
                    continue
            elif len(sources) >= min_sources:
                clear = at_least(len(sources), min_sources, self.factor) and at_least(months, min_months, self.factor)
                confidence, reason = ("high", None) if clear else ("moderate", "thresholds barely met")
            elif len(sources) == 1:
                confidence, reason = "moderate", f"one source only ({sources[0]})"
            else:
                continue
            is_course = any(re.fullmatch(c, token) if c.startswith("^") else c == token for c in courses)
            evidence = [f"{' + '.join(sources)}", f"{months} months", f"last {t.get('last_seen')}"]
            share = self.space_share(token)
            if share is not None:
                evidence.append(f"{share}% of stored space")
            c = candidate("Projects / Courses", display(token), confidence, "R-PROJECT", evidence,
                          t.get("last_seen"), status=self.project_status(t), kind="course" if is_course else "project")
            c["first_seen"] = t.get("first_seen")
            if reason:
                c["tag"] = tag(confidence, f"{reason}; {', '.join(evidence)}")
            self.project_tokens.add(token)
            out.append(c)
        if not out:
            self.clarify("Projects / Courses", "R-PROJECT",
                         "Which projects or courses do you work on in this environment?")
        return out

    def space_share(self, token: str) -> int | None:
        """Percent of stored space in top-level folders or labels named with the token (weight dimension).

        Evidence only: it never changes a confidence. None below 1% or without weight data.
        """
        by_folder = (self.agg.get("weight") or {}).get("bytes_by_folder") or {}
        total = sum(v for v in by_folder.values() if isinstance(v, (int, float)))
        if not total:
            return None
        used = sum(v for f, v in by_folder.items() if isinstance(v, (int, float)) and token in norm_words(f))
        share = round(100 * used / total)
        return share if share >= 1 else None

    def project_status(self, t: dict) -> str | None:
        idle = self.days_since(t.get("last_seen"))
        st = self.params.get("R-STATUS")
        if st and idle is not None and idle >= st.get("min_idle_days", 30) \
                and len(t.get("closure_signals", [])) >= st.get("min_closure_signals", 1):
            return "closed"
        act = self.params.get("R-ACTIVE")
        if act is None or idle is None:
            return None
        return "active" if idle <= act.get("active_days", 60) else "paused"

    # R-CONTACT-KEY
    def contacts(self) -> list[dict]:
        if not self.usable("R-CONTACT-KEY"):
            return []
        p = self.params["R-CONTACT-KEY"]
        start = self.as_of - timedelta(days=p.get("window_days", 90))
        out = []
        for c in self.agg["relationships"].get("contacts", []):
            recent = [d for d in c.get("exchange_dates", []) if (day(d) or date.min) >= start]
            if len(recent) < p.get("min_reciprocal", 5) or self.is_excluded(c.get("domain", "")):
                continue
            institutional = norm(c.get("domain", "")) not in self.free_mail and not c["address"].startswith("person-")
            value = c["address"] if institutional else f"Contact at {c.get('domain')} (role to confirm)"
            evidence = [f"{len(recent)} reciprocal exchanges in {p.get('window_days', 90)} days",
                        f"last {c.get('last_seen')}"]
            out.append(candidate("Key contacts", value, "moderate", "R-CONTACT-KEY", evidence, c.get("last_seen"),
                                 reason=f"approve storing this contact; {', '.join(evidence)}"))
        return out

    # R-INTEREST-STABLE
    def interests(self) -> list[dict]:
        if not self.usable("R-INTEREST-STABLE"):
            return []
        p = self.params["R-INTEREST-STABLE"]
        min_types, stable = p.get("min_signal_types", 2), p.get("stable_months", 3)
        out = []
        for t in self.agg["topics"]:
            topic, types = t["topic"], t.get("signal_types", [])
            if t.get("obligatory") or topic in self.project_tokens or self.is_excluded(topic):
                continue
            if len(types) < min_types:
                continue
            is_stable = t.get("months_active", 0) >= stable
            confidence = "high" if is_stable and len(types) > min_types else "moderate"
            evidence = [" + ".join(types), f"{t.get('months_active', 0)} months", f"last {t.get('last_seen')}"]
            out.append(candidate("Interests", display(topic), confidence, "R-INTEREST-STABLE", evidence,
                                 t.get("last_seen"), kind="stable" if is_stable else "temporary"))
        return out

    # R-RECURRING
    def rhythms(self) -> list[dict]:
        if not self.usable("R-RECURRING"):
            return []
        p = self.params["R-RECURRING"]
        minimum = p.get("min_occurrences", 3)
        out = []
        for r in self.agg["recurring"]:
            if not r.get("period") or r.get("occurrences", 0) < minimum or self.is_excluded(r["pattern"]):
                continue
            confidence = "high" if at_least(r["occurrences"], minimum, self.factor) else "moderate"
            dates = r.get("dates") or [None]
            evidence = [f"{r['occurrences']} occurrences", f"{r['period']}", f"last {dates[-1]}"]
            value = r["pattern"].replace("#", "").strip().capitalize()
            out.append(candidate("Responsibilities and rhythms", value, confidence, "R-RECURRING", evidence,
                                 dates[-1], kind=r["period"]))
        return out

    # R-STYLE
    def style(self) -> list[dict]:
        if not self.usable("R-STYLE"):
            return []
        p, g, f = self.params["R-STYLE"], self.agg["grouping"], self.factor
        is_email = self.agg.get("env_type") == "email"
        volume = g.get("messages" if is_email else "files")
        minimum = p.get("email_min_messages" if is_email else "min_files", 0)
        if volume is not None and volume < minimum:
            self.skipped.append({"rule_id": "R-STYLE", "reason": f"too few items to tell a style ({volume} < {minimum})"})
            return []
        if is_email:
            lab, inbox = g.get("labeled_pct"), g.get("inbox_pct")
            if lab is None or inbox is None:
                self.skipped.append({"rule_id": "R-STYLE", "reason": "aggregate lacks labeled_pct or inbox_pct"})
                return []
            matches = {
                "filer": (lab >= p["email_filer_min_labeled_pct"], at_least(lab, p["email_filer_min_labeled_pct"], f)),
                "piler": (inbox >= p["email_piler_min_inbox_pct"], at_least(inbox, p["email_piler_min_inbox_pct"], f)),
                "searcher": (lab <= p["email_searcher_max_labeled_pct"] and inbox <= p["email_searcher_max_inbox_pct"],
                             at_most(lab, p["email_searcher_max_labeled_pct"], f)
                             and at_most(inbox, p["email_searcher_max_inbox_pct"], f)),
            }
            evidence = [f"{lab}% of messages labeled", f"{inbox}% in inbox", f"{g.get('labels_used', 0)} labels"]
        else:
            depth, loose = g.get("avg_depth", 0.0), g.get("loose_files_pct", 0.0)
            matches = {
                "filer": (depth >= p["filer_min_depth"] and loose <= p["filer_max_loose_pct"],
                          at_least(depth, p["filer_min_depth"], f) and at_most(loose, p["filer_max_loose_pct"], f)),
                "piler": (loose >= p["piler_min_loose_pct"], at_least(loose, p["piler_min_loose_pct"], f)),
                "searcher": (depth <= p["searcher_max_depth"] and loose < p["piler_min_loose_pct"],
                             at_most(depth, p["searcher_max_depth"], f)),
            }
            evidence = [f"average depth {depth}", f"{loose}% loose files", f"{g.get('folder_count', 0)} folders"]
        hit = [name for name, (ok, _) in matches.items() if ok]
        if len(hit) == 1:
            confidence = "high" if matches[hit[0]][1] else "moderate"
            return [candidate("Organizing style", hit[0], confidence, "R-STYLE", evidence)]
        reason = "no single style matches" if not hit else f"matches {' and '.join(hit)}"
        return [candidate("Organizing style", "mixed", "moderate", "R-STYLE", evidence,
                          reason=f"{reason}; {', '.join(evidence)}")]

    # R-ROLE
    def role(self) -> list[dict]:
        if not self.usable("R-ROLE"):
            return []
        p = self.params["R-ROLE"]
        signals = [s for s in self.agg["role_signals"] if not self.is_excluded(str(s.get("value", "")))]
        kinds = {s.get("kind") for s in signals}
        if len(kinds) < p.get("min_signal_kinds", 2):
            self.clarify("Identity", "R-ROLE", "What is your role in this environment?")
            return []
        high = ("signature" in kinds and len(kinds) >= 2) or len(kinds) >= p.get("high_min_signal_kinds", 3)
        evidence = [f"{s['kind']}: {s.get('value')}" for s in signals]
        return [candidate("Identity", "Role to name from these signals", "high" if high else "moderate",
                          "R-ROLE", evidence)]

    # comparison with an existing profile
    def compare(self, candidates: list[dict]) -> list[dict]:
        if self.profile is None:
            return candidates
        rejected = [self.split_rejected(r) for r in self.profile.get("Rejected", [])]
        kept = []
        for c in candidates:
            if c["value"] is None:
                kept.append(c)
                continue
            if any(sec == c["section"] and self.same(key, c["value"]) for sec, key in rejected):
                continue
            line = self.find_line(c)
            if line is None:
                c["change"] = "added"
                near = self.near_line(c)
                if near:
                    c["possible_match"] = near
            else:
                old = self.line_status(c["section"], line)
                if c["section"] == "Projects / Courses" and c["status"] and old and c["status"] != old:
                    c["change"] = "closed" if c["status"] == "closed" else "changed"
                elif old == "inactive" and c["section"] != "Projects / Courses":
                    c["change"] = "changed"
                c["value"] = self.first_cell(line)
            kept.append(c)
        decayed = self.decay(kept)
        # A status change from R-DECAY or R-STATUS replaces any other proposal for the same line.
        keys = {(c["section"], norm(c["value"])) for c in decayed}
        kept = [c for c in kept if c["value"] is None or (c["section"], norm(c["value"])) not in keys]
        return kept + decayed

    def split_rejected(self, row: dict) -> tuple[str, str]:
        return profile_io.split_line_ref(next(iter(row.values()), ""))

    @staticmethod
    def first_cell(row: dict) -> str:
        return re.sub(r"\s*\(inactive\)\s*$", "", next(iter(row.values()), "")).strip()

    @staticmethod
    def key(text: str) -> str:
        """Comparison key: lowercase, no accents, no "(inactive)", words joined by one space."""
        return " ".join(norm_words(re.sub(r"\(inactive\)", "", str(text))))

    @staticmethod
    def where_key(text: str) -> str:
        return " ".join(w for w in norm_words(text) if w not in {"label", "folder", "carpeta", "etiqueta"})

    def same(self, cell: str, value: str) -> bool:
        """Exact match only. "Atlas" and "Atlas II" are different lines."""
        return self.key(cell) == self.key(value)

    def find_line(self, c: dict) -> dict | None:
        for row in self.profile.get(c["section"], []):
            if self.same(self.first_cell(row), c["value"]):
                return row
            where = row.get("Where it lives") or row.get("Institutional address") or ""
            if where and self.where_key(where) == self.key(c["value"]):
                return row
        return None

    def near_line(self, c: dict) -> str | None:
        """An existing line whose words contain the candidate's words, offered as a hint only."""
        want = set(norm_words(c["value"]))
        for row in self.profile.get(c["section"], []):
            if want and want <= set(norm_words(self.first_cell(row))):
                return self.first_cell(row)
        return None

    def line_status(self, section: str, row: dict) -> str | None:
        if section == "Projects / Courses":
            return norm(row.get("Status", "")) or None
        return "inactive" if "(inactive)" in next(iter(row.values()), "") else "active"

    def decay(self, candidates: list[dict]) -> list[dict]:
        """R-DECAY and R-STATUS for existing lines."""
        out = []
        d = self.params.get("R-DECAY")
        st = self.params.get("R-STATUS")
        tokens = {self.key(t["token"]): t for t in self.agg.get("tokens", [])}
        by_value = {(c["section"], norm(c["value"] or "")): c for c in candidates}

        for row in self.profile.get("Projects / Courses", []):
            name, status = self.first_cell(row), norm(row.get("Status", ""))
            if status in {"closed", "inactive"}:
                continue
            match = by_value.get(("Projects / Courses", norm(name)))
            tok = tokens.get(self.key(name)) or tokens.get(self.where_key(row.get("Where it lives", "")))
            last = max(filter(None, [day(row.get("Last seen")), day(match and match["last_seen"]),
                                     day(tok and tok.get("last_seen"))]), default=None)
            idle = (self.as_of - last).days if last else None
            if st and tok and idle is not None and idle >= st.get("min_idle_days", 30) \
                    and len(tok.get("closure_signals", [])) >= st.get("min_closure_signals", 1):
                out.append(self.status_change(row, name, "closed", "R-STATUS",
                                              [f"closure: {', '.join(tok['closure_signals'])}",
                                               f"idle {idle} days"], last))
            elif d and idle is not None and idle > d.get("projects_days", 90):
                out.append(self.status_change(row, name, "inactive", "R-DECAY",
                                              [f"no signal for {idle} days"], last))

        if d:
            topics = {self.key(t["topic"]): t for t in self.agg.get("topics", [])}
            for row in self.profile.get("Interests", []):
                name = self.first_cell(row)
                if "(inactive)" in next(iter(row.values()), ""):
                    continue
                t = topics.get(self.key(name))
                last = max(filter(None, [day(row.get("Last seen")), day(t and t.get("last_seen"))]), default=None)
                if last and (self.as_of - last).days > d.get("interests_days", 365):
                    out.append(self.status_change(row, name, "inactive", "R-DECAY",
                                                  [f"no signal for {(self.as_of - last).days} days"], last,
                                                  section="Interests"))
            contacts = {norm(c["address"]): c for c in self.agg.get("relationships", {}).get("contacts", [])}
            for row in self.profile.get("Key contacts", []):
                c = contacts.get(norm(row.get("Institutional address", "")))
                last = day(c and c.get("last_seen"))
                if last and (self.as_of - last).days > d.get("contacts_days", 365):
                    out.append(self.status_change(row, self.first_cell(row), "inactive", "R-DECAY",
                                                  [f"no exchange for {(self.as_of - last).days} days"], last,
                                                  section="Key contacts"))
            for row in self.profile.get("Responsibilities and rhythms", []):
                name = self.first_cell(row)
                period = PERIOD_DAYS.get(norm(row.get("Period", "")))
                r = next((r for r in self.agg.get("recurring", [])
                          if self.key(r["pattern"].replace("#", " ")) == self.key(name)), None)
                last = day(r and (r.get("dates") or [None])[-1])
                if period and last and (self.as_of - last).days > period * d.get("rhythm_missed_occurrences", 3):
                    out.append(self.status_change(row, name, "inactive", "R-DECAY",
                                                  [f"last occurrence {last.isoformat()}"], last,
                                                  section="Responsibilities and rhythms"))
        return out

    def status_change(self, row, name, change, rule_id, evidence, last, section="Projects / Courses") -> dict:
        c = candidate(section, name, "high", rule_id, evidence, last.isoformat() if last else None,
                      status=change if section == "Projects / Courses" else None)
        c["change"] = change
        return c

    def run(self) -> dict:
        # R-ACTIVE and R-STATUS run inside projects(). R-DECAY runs in compare(). R-VALIDATION is for validation.md.
        candidates = self.role() + self.projects() + self.contacts() + self.interests() + self.rhythms() + self.style()
        candidates = self.compare(candidates)
        order = {s: i for i, s in enumerate(SECTION_ORDER)}
        self.clarifications.sort(key=lambda c: order.get(c["section"], len(order)))
        kept = self.clarifications[: self.max_clarifications]
        candidates += kept
        candidates.sort(key=lambda c: (order.get(c["section"], len(order)), c["confidence"] == "none"))
        return {
            "environment": self.agg.get("environment"),
            "as_of": self.as_of.isoformat(),
            "candidates": candidates,
            "clarifications": [c["tag"][len("[NEEDS CLARIFICATION: "):-1] for c in kept],
            "skipped_rules": self.skipped,
            "warnings": self.warnings,
        }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("aggregate")
    ap.add_argument("--rules", default=str(DEFAULT_RULES), help="default: ../assets/rules.json")
    ap.add_argument("--defaults", default=str(DEFAULT_DEFAULTS), help="default: scripts/defaults.json")
    ap.add_argument("--out", help="default: candidates-<environment>.json next to the aggregate")
    ap.add_argument("--profile", help="existing profiles/profile-<environment>.md to compare with")
    ap.add_argument("--signature", action="append", default=[], metavar="TEXT",
                    help="role evidence read at N3, such as a signature's title line; adds a `signature` role "
                         "signal. Write the function and institution, never the person's name. Repeatable.")
    args = ap.parse_args(argv)

    try:
        agg = read_json(Path(args.aggregate), "aggregate")
        rules_doc = read_json(Path(args.rules), "rules")
        free_mail = set(read_json(Path(args.defaults), "defaults").get("email", {}).get("free_mail_domains", []))
        if not free_mail:
            raise InputError("defaults.json defines no email.free_mail_domains")
        if not isinstance(rules_doc.get("rules"), list):
            raise InputError("rules.json must contain a `rules` list")
        profile = parse_profile(Path(args.profile)) if args.profile else None
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    for text in args.signature:
        add_signature(agg, text)
    engine = RuleEngine(agg, rules_doc, profile, free_mail)
    result = engine.run()
    result = {"environment": result.pop("environment"), "rules_version": rules_doc.get("version"), **result}
    for w in engine.warnings:
        print(f"warning: {w}", file=sys.stderr)

    out = Path(args.out) if args.out else Path(args.aggregate).with_name(f"candidates-{result['environment']}.json")
    try:
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        print(f"error: cannot write {out}: {exc}", file=sys.stderr)
        return 2
    counts = {lvl: sum(1 for c in result["candidates"] if c["confidence"] == lvl) for lvl in ("high", "moderate", "none")}
    print(f"{result['environment']}: {counts['high']} high, {counts['moderate']} moderate, "
          f"{len(result['clarifications'])} clarifications, {len(result['skipped_rules'])} skipped rules -> {out}",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
