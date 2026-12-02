#!/usr/bin/env python3
"""Aggregate signals-<environment>.json into the metrics that apply_rules.py reads.

Works for any environment (email, local, cloud). The input schema is in
references/signals-format.md. The rules that read this output are in
references/inference-rules.md.

Usage:
  python aggregate_signals.py signals-<environment>.json [--out signals-<environment>.aggregate.json]
                              [--rules ../assets/rules.json]

Noise: items whose `noise` is not null never count toward identity, tokens, contacts,
attention, weight or activity. They are counted in `noise_counts`. Items marked
`automated` are also counted as tools.

Safety, applied before anything is counted:
- Items whose name or path contains a phrase from `injection_markers`, or an imperative from
  `injection_verbs` together with a word from `injection_targets` (assets/rules.json), are left
  out entirely and counted in `flags.possible_injection`. Report them to the person.
- Words from `excluded_topics`, plurals included, never become tokens, topics, patterns or role
  signals. A personal excluded zone appears only as a hash of its path.
- First names from `person_first_names`, the word after them, and the words of contacts' address
  names never become tokens (`flags.suppressed_person_names`).
- Each item or thread gives a token one source only, so sources are independent evidence.
- Addresses at a domain in `email.free_mail_domains` (scripts/defaults.json) are replaced by
  stable pseudonyms such as person-1@gmail.com before contacts are computed.
- Free text copied into the output (folder names, patterns) is cut to 40 characters.

Output schema (dates are YYYY-MM-DD, months are YYYY-MM):
{
  "environment": str, "env_type": "email|local|cloud", "window": {"from", "to"},
  "as_of": date                       # window.to; every "days since" counts from here
  "relationships": {
    "contacts": [{
      "address": str, "domain": str,
      "sent": int,                    # user -> contact
      "received": int,                # contact -> user
      "reciprocal_exchanges": int,    # contact messages that follow a user send, at most one per thread
      "exchange_dates": [date],       # date of each reciprocal exchange
      "initiated_by_user": int,       # threads with this contact whose first message is the user's
      "last_seen": date }],
    "internal_external_ratio": float | null   # share of interactions with the user's own domain, 0-1
  },
  "tokens": [{
    "token": str, "count": int,       # distinct contributions (one per thread for mail)
    "sources": [subjects|filenames|folders|labels],
    "months_active": int, "months": [month], "first_seen": date, "last_seen": date,
    "closure_signals": [str] }],      # closure terms from assets/rules.json seen with the token
  "topics": [{                        # candidate interests, from attention actions
    "topic": str, "signal_types": [replied|starred|viewed|own_file|revisited],
                                      # revisited: an own file modified in a later month than created
    "months_active": int, "last_seen": date,
    "obligatory": bool }],            # every signal came from material the user did not choose
  "recurring": [{"pattern": str, "period": "weekly|monthly|term",
                 "occurrences": int, "dates": [date]}],
  "extensions": {ext: int},           # own items only
  "grouping": {"avg_depth": float, "loose_files_pct": float, "top_folders": [{"folder", "files"}],
               "labels_used": int, "labeled_pct": float | null, "inbox_pct": float | null,
               "folder_count": int, "files": int, "messages": int},
  "sensitive_zones": [{"path": str, "kind": "third_party|excluded_personal"}],
  "flags": {"possible_injection": int, "suppressed_sensitive_terms": int},
  "attention": {"starred": int, "viewed_not_owned": int, "repeated_modifications": int, "replied": int},
  "weight": {"bytes_by_folder": {folder: int}, "bytes_by_ext": {ext: int}},
  "tools": [{"sender_or_app": str, "count": int}],
  "role_signals": [{"kind": "domain|tool|folder_taxonomy|recipient_pattern|sensitive_zone", "value": str,
                    "level": "N0|N1"}],
  "monthly_activity": {month: int},   # items the user acted on
  "noise_counts": {reason: int},
  "warnings": {"items_missing_optional": int, "fields": {field: int}, "items_without_date": int}
}

Percentages (`*_pct`) run from 0 to 100.
Exit codes: 0 finished, 1 invalid input or unreadable rules/defaults, 2 output could not be written.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from textnorm import matches, strip_accents, term_set, words as raw_words  # noqa: E402

# Defaults. Change them here.
MAX_TOKENS = 500       # Tokens kept in the output, most frequent first.
MAX_TOPICS = 200       # Topics kept in the output.
TOP_FOLDERS = 10       # Folders listed in grouping.top_folders.
MIN_TOKEN_LENGTH = 3   # Shorter tokens are dropped, except course codes.
MAX_FREE_TEXT = 40     # Characters of free text (folder names, patterns) copied into the output.

DEFAULT_RULES = Path(__file__).resolve().parent.parent / "assets" / "rules.json"
DEFAULT_DEFAULTS = Path(__file__).resolve().parent / "defaults.json"
REQUIRED_TOP = ("environment", "env_type", "window", "items")
REQUIRED_ITEM = ("id", "kind", "name", "path", "by_user", "action", "counterparts", "noise")
OPTIONAL_ITEM = ("ext", "created", "modified", "thread_id", "size_bytes")

STOPWORDS = set("""
a al algo ante antes como con contra cual cuando de del desde donde durante e el ella ellas ellos en
entre era es esa ese eso esta este esto estos estas fue ha hay la las le les lo los mas me mi mis muy
nada ni no nos nuestra nuestro o os otra otro para pero poco por porque que quien se sea segun ser si
sin sobre son su sus tambien te tiene todo todos tu tus un una unas uno unos ya y yo hola gracias favor
the and for with from this that these those your our you are was were has have had not but all any
can will would about into over under after before than then them they their there here what when where
which who why how out off per via new old hello thanks please
re fw fwd rv reenviar
""".split())
AUTO_NAME_WORDS = set("""
img image imagen dsc dcim pxl scan scanned screenshot captura pantalla untitled titulo documento document
doc file archivo copy copia final draft borrador version rev nuevo nueva new
pdf docx doc xlsx xls pptx ppt txt csv jpg jpeg png gif zip rar mp4 mp3 odt
""".split())
MONTH_WORDS = set("""
enero febrero marzo abril mayo junio julio agosto septiembre setiembre octubre noviembre diciembre
january february march april june july august september october november december
""".split())
SYSTEM_LABELS = {
    "inbox", "sent", "draft", "drafts", "spam", "trash", "important", "starred", "unread", "chat",
    "sent items", "deleted items", "junk email", "archive", "outbox",
}
INBOX_LABELS = {"inbox"}
PILE_DIRS = {"desktop", "escritorio", "downloads", "descargas"}
TOOL_HINTS = {
    "moodle": "Moodle", "classroom": "Google Classroom", "instructure": "Canvas", "canvas": "Canvas",
    "atlassian": "Jira", "jira": "Jira", "github": "GitHub", "gitlab": "GitLab",
    "salesforce": "Salesforce", "hubspot": "HubSpot", "sap": "SAP", "odoo": "Odoo",
    "zoom": "Zoom", "teams": "Microsoft Teams",
}
OUT_ACTIONS = {"sent", "replied", "created", "modified"}
ATTENTION_ACTIONS = {"replied": "replied", "starred": "starred", "viewed": "viewed"}

CODE_RE = re.compile(r"\b([A-Za-z]{2,4})[-_ ]?(\d{3,4})\b")
YEAR_RE = re.compile(r"^(19|20)\d{2}$")
SUBJECT_PREFIX_RE = re.compile(r"^\s*((re|rv|fw|fwd|reenviar)\s*:\s*)+", re.I)


class InputError(Exception):
    pass


# ---------- text ----------

def join_codes(text: str) -> str:
    """MAT-101 or MAT 101 -> MAT101, but not a word followed by a year."""
    def join(m: re.Match) -> str:
        if YEAR_RE.match(m.group(2)) or m.group(1).lower() in AUTO_NAME_WORDS:
            return m.group(0)
        return m.group(1) + m.group(2)
    return CODE_RE.sub(join, text)


def stem(name: str) -> str:
    return re.sub(r"\.[A-Za-z0-9]{1,5}$", "", name)


def tokenize(text: str) -> list[str]:
    """Lowercase, no accents, no stopwords, no bare numbers or dates. Keeps codes like mat101."""
    text = strip_accents(join_codes(text)).lower()
    out = []
    for tok in re.split(r"[^a-z0-9]+", text):
        if not tok or tok.isdigit():
            continue
        letters = re.match(r"[a-z]*", tok).group(0)
        is_code = (bool(re.fullmatch(r"[a-z]{2,4}\d{3,4}", tok)) and not YEAR_RE.match(tok[-4:])
                   and letters not in AUTO_NAME_WORDS)
        if not is_code:
            if len(tok) < MIN_TOKEN_LENGTH or re.search(r"\d", tok):
                continue
            if tok in STOPWORDS or tok in AUTO_NAME_WORDS or tok in MONTH_WORDS:
                continue
        out.append(tok)
    return out


def pattern_of(text: str) -> str:
    """Name with prefixes, extension, numbers, dates and month names removed."""
    text = strip_accents(SUBJECT_PREFIX_RE.sub("", stem(text))).lower()
    words = []
    for tok in re.split(r"[^a-z0-9]+", text):
        if not tok:
            continue
        words.append("#" if tok.isdigit() or tok in MONTH_WORDS or re.fullmatch(r"\d+[a-z]{0,2}", tok) else tok)
    collapsed = re.sub(r"(# ?)+", "# ", " ".join(words)).strip()
    return collapsed


def domain_of(counterpart: str) -> str:
    return counterpart.rsplit("@", 1)[-1].lower()


# ---------- items ----------

def parse_day(value) -> date | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None


def item_day(it: dict) -> date | None:
    first, second = ("created", "modified") if it.get("action") in {"sent", "received", "replied", "created"} \
        else ("modified", "created")
    return parse_day(it.get(first)) or parse_day(it.get(second))


def segments(it: dict) -> list[str]:
    path = it.get("path")
    if isinstance(path, list):
        return [p for p in path if isinstance(p, str)]
    return [p for p in str(path or "").split("/") if p]


def user_labels(it: dict) -> list[str]:
    path = it.get("path")
    if not isinstance(path, list):
        return []
    return [p for p in path if isinstance(p, str) and p.lower() not in SYSTEM_LABELS
            and not p.upper().startswith("CATEGORY_")]


def month(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


# ---------- validation ----------

def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise InputError(f"input not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON in {path}: line {exc.lineno}, column {exc.colno}: {exc.msg}")
    if not isinstance(data, dict):
        raise InputError("the top level must be a JSON object")
    missing = [k for k in REQUIRED_TOP if k not in data]
    if missing:
        raise InputError(f"missing required top-level fields: {', '.join(missing)}")
    if not isinstance(data["items"], list):
        raise InputError("`items` must be a list")
    if not isinstance(data["window"], dict) or "to" not in data["window"]:
        raise InputError("`window` must be an object with `from` and `to`")
    for i, it in enumerate(data["items"]):
        if not isinstance(it, dict):
            raise InputError(f"item {i} is not an object")
        lack = [k for k in REQUIRED_ITEM if k not in it]
        if lack:
            raise InputError(f"item {i} (id {it.get('id', '?')!r}) lacks required fields: {', '.join(lack)}")
    return data


def load_rules(path: Path) -> dict:
    """Rule params by ID under "params", plus the safety lists of rules.json."""
    try:
        rules = json.loads(path.read_text(encoding="utf-8"))
        out = {"params": {r["id"]: r.get("params", {}) for r in rules["rules"]}}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise InputError(f"cannot read rules from {path}: {exc}")
    for key in ("excluded_topics", "sensitive_zone_terms", "injection_markers", "injection_verbs",
                "injection_targets", "person_first_names"):
        out[key] = rules.get(key, [])
    if not out["excluded_topics"] or not out["injection_markers"]:
        raise InputError(f"{path} defines no excluded_topics or injection_markers")
    return out


def load_free_mail(path: Path) -> set[str]:
    try:
        domains = json.loads(path.read_text(encoding="utf-8"))["email"]["free_mail_domains"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise InputError(f"cannot read email.free_mail_domains from {path}: {exc}")
    if not domains:
        raise InputError(f"{path} defines no email.free_mail_domains")
    return {d.lower() for d in domains}


def zone_hash(path: str) -> str:
    """sha256 of the lowercased relative path with "/", first 16 hex digits."""
    return "sha256:" + hashlib.sha256(path.replace("\\", "/").lower().encode("utf-8")).hexdigest()[:16]


def clip(text: str) -> str:
    return text if len(text) <= MAX_FREE_TEXT else text[: MAX_FREE_TEXT - 1] + "…"


# ---------- aggregation ----------

class Aggregator:
    def __init__(self, data: dict, rules: dict, free_mail: set[str] | None = None):
        self.data = data
        self.env_type = data["env_type"]
        params = rules.get("params", {})
        self.closure_terms = [strip_accents(t).lower() for t in params.get("R-STATUS", {}).get("closure_terms", [])]
        self.recurring_params = params.get("R-RECURRING", {})
        self.excluded = term_set(rules.get("excluded_topics", []))
        self.markers = [" ".join(raw_words(m)) for m in rules.get("injection_markers", [])]
        self.injection_verbs = set(raw_words(" ".join(rules.get("injection_verbs", []))))
        self.injection_targets = set(raw_words(" ".join(rules.get("injection_targets", []))))
        self.first_names = term_set(rules.get("person_first_names", []))
        self.contact_names = {w for i in data["items"] for cp in (i.get("counterparts") or [])
                              if "@" in cp and not cp.lower().startswith("person-")
                              for w in raw_words(cp.split("@", 1)[0]) if len(w) >= MIN_TOKEN_LENGTH}
        self.person_names: set[str] = set()
        self.free_mail = free_mail or set()
        env = str(data["environment"])
        self.user_domain = domain_of(env) if "@" in env else None
        self.warnings = {"items_missing_optional": 0, "fields": Counter(), "items_without_date": 0}
        self.flags = {"possible_injection": 0, "suppressed_sensitive_terms": 0, "suppressed_person_names": 0}
        self.suppressed: set[str] = set()
        self.noise_counts: Counter = Counter()
        self.tools: Counter = Counter()
        self.zones: list[dict] = []
        self.signal: list[dict] = []
        for it in data["items"]:
            lack = [k for k in OPTIONAL_ITEM if k not in it]
            if lack:
                self.warnings["items_missing_optional"] += 1
                self.warnings["fields"].update(lack)
            if self.looks_like_injection(it):
                self.flags["possible_injection"] += 1
                continue
            if it.get("noise"):
                self.noise_counts[it["noise"]] += 1
                if it["noise"] == "automated":
                    self.count_tool(it)
                if it["noise"] == "sensitive_zone":
                    self.add_zone(it)
                continue
            if it["kind"] in {"message", "file"} and item_day(it) is None:
                self.warnings["items_without_date"] += 1
            self.signal.append(self.pseudonymize(it))
        self.flags["suppressed_sensitive_terms"] = len(self.suppressed)

    # safety
    def looks_like_injection(self, it: dict) -> bool:
        """A known phrase, or an imperative verb aimed at instructions, files or secrets."""
        for part in [str(it.get("name") or "")] + segments(it):
            ws = raw_words(part)
            text = " ".join(ws)
            if any(m and m in text for m in self.markers):
                return True
            if set(ws) & self.injection_verbs and set(ws) & self.injection_targets:
                return True
        return False

    def pseudonymize(self, it: dict) -> dict:
        cps = it.get("counterparts") or []
        if not any(domain_of(cp) in self.free_mail and not cp.lower().startswith("person-") for cp in cps):
            return it
        it = dict(it)
        it["counterparts"] = [self.pseudonym(cp) for cp in cps]
        return it

    def pseudonym(self, address: str) -> str:
        address = address.lower()
        dom = domain_of(address)
        if dom not in self.free_mail or address.startswith("person-"):
            return address
        if not hasattr(self, "_aliases"):
            personal = sorted({cp.lower() for i in self.data["items"] for cp in (i.get("counterparts") or [])
                               if domain_of(cp) in self.free_mail and not cp.lower().startswith("person-")})
            self._aliases = {a: f"person-{n}@{domain_of(a)}" for n, a in enumerate(personal, 1)}
        return self._aliases[address]

    def clean(self, words: list[str]) -> list[str]:
        """Drop sensitive words (plurals included) and person names, counting what was dropped.

        A first name removes itself and the word after it, which is usually a surname.
        """
        kept, skip_next = [], False
        for w in words:
            if skip_next:
                skip_next = False
                if not re.search(r"\d", w):
                    self.person_names.add(w)
                    continue
            if matches(w, self.excluded):
                self.suppressed.add(w)
            elif matches(w, self.first_names):
                self.person_names.add(w)
                skip_next = True
            elif w in self.contact_names:
                self.person_names.add(w)
            else:
                kept.append(w)
        return kept

    def add_zone(self, it: dict) -> None:
        """Third-party zones keep their path. Personal excluded zones keep only a hash of it,
        so the profile never names the sensitive category. Other skills hash their own paths
        the same way to recognize the zone."""
        path = str(it.get("id"))
        if any(matches(w, self.excluded) for w in raw_words(str(it.get("name") or ""))):
            self.zones.append({"path": zone_hash(path), "kind": "excluded_personal"})
        else:
            self.zones.append({"path": path, "kind": "third_party"})

    def count_tool(self, it: dict) -> None:
        for cp in it.get("counterparts") or []:
            dom = domain_of(cp)
            app = next((name for key, name in TOOL_HINTS.items() if key in dom.split(".")), None)
            self.tools[app or dom] += 1

    # relationships
    def relationships(self) -> dict:
        events: dict[str, list[tuple[date, str, str]]] = defaultdict(list)
        for it in self.signal:
            day = item_day(it)
            if day is None or not it.get("counterparts"):
                continue
            direction = "out" if it["by_user"] else "in"
            thread = it.get("thread_id") or it["id"]
            for cp in it["counterparts"]:
                events[cp.lower()].append((day, direction, thread))

        contacts, internal, external = [], 0, 0
        for address, evs in events.items():
            evs.sort(key=lambda e: (e[0], e[1] != "out"))
            pending, counted, dates = False, set(), []
            for day, direction, thread in evs:
                if direction == "out":
                    pending = True
                elif pending and thread not in counted:
                    counted.add(thread)
                    dates.append(day.isoformat())
                    pending = False
            first_by_thread: dict[str, tuple[date, str]] = {}
            for day, direction, thread in evs:
                first_by_thread.setdefault(thread, (day, direction))
            dom = domain_of(address)
            if self.user_domain:
                if dom == self.user_domain:
                    internal += len(evs)
                else:
                    external += len(evs)
            contacts.append({
                "address": address,
                "domain": dom,
                "sent": sum(1 for e in evs if e[1] == "out"),
                "received": sum(1 for e in evs if e[1] == "in"),
                "reciprocal_exchanges": len(dates),
                "exchange_dates": dates,
                "initiated_by_user": sum(1 for d, direction in first_by_thread.values() if direction == "out"),
                "last_seen": max(e[0] for e in evs).isoformat(),
            })
        contacts.sort(key=lambda c: (-c["reciprocal_exchanges"], -c["sent"], c["address"]))
        total = internal + external
        ratio = round(internal / total, 3) if self.user_domain and total else None
        return {"contacts": contacts, "internal_external_ratio": ratio}

    # tokens
    def closure_hits(self, it: dict) -> set[str]:
        text = strip_accents(" ".join([str(it.get("name") or "")] + segments(it))).lower()
        words = set(re.split(r"[^a-z0-9]+", text))
        return {t for t in self.closure_terms if (t in text if " " in t else t in words)}

    def token_contributions(self, it: dict) -> list[tuple[str, str, str]]:
        """(source, key, text) triples, most specific source first.

        The key is one piece of evidence: a thread or an item. tokens() lets each key give a
        token one source only, so a file named after its own folder, or a message whose subject
        repeats its label, never counts as two independent sources.
        """
        out = []
        kind, action = it["kind"], it.get("action")
        if kind == "message" and it["by_user"] and action in {"sent", "replied"}:
            key = it.get("thread_id") or it["id"]
            out.append(("subjects", f"t:{key}", it.get("name") or ""))
            out += [("labels", f"t:{key}", lab) for lab in user_labels(it)]
        elif kind == "file" and it["by_user"]:
            out.append(("filenames", f"i:{it['id']}", stem(it.get("name") or "")))
            out += [("folders", f"i:{it['id']}", seg) for seg in segments(it)]
        elif kind == "folder" and it["by_user"]:
            out.append(("folders", f"i:{it['id']}", it.get("name") or ""))
        elif kind == "label":
            out.append(("labels", f"i:{it['id']}", it.get("name") or ""))
        return out

    def tokens(self) -> list[dict]:
        acc: dict[str, dict] = {}
        for it in self.signal:
            days = self.item_days(it)
            hits = self.closure_hits(it)
            for source, key, text in self.token_contributions(it):
                for tok in set(self.clean(tokenize(text))):
                    t = acc.setdefault(tok, {"keys": {}, "days": set(), "closure": set()})
                    t["keys"].setdefault(key, source)  # first, most specific source wins
                    t["closure"] |= hits
                    t["days"] |= days
        order = ["subjects", "filenames", "folders", "labels"]
        result = []
        for tok, t in acc.items():
            months = sorted({month(d) for d in t["days"]})
            result.append({
                "token": tok,
                "count": len(t["keys"]),
                "sources": [s for s in order if s in set(t["keys"].values())],
                "months_active": len(months),
                "months": months,
                "first_seen": min(t["days"]).isoformat() if t["days"] else None,
                "last_seen": max(t["days"]).isoformat() if t["days"] else None,
                "closure_signals": sorted(t["closure"]),
            })
        result.sort(key=lambda r: (-len(r["sources"]), -r["count"], r["token"]))
        return result[:MAX_TOKENS]

    # topics
    def topics(self) -> list[dict]:
        acc: dict[str, dict] = {}
        for it in self.signal:
            action = it.get("action")
            if action in ATTENTION_ACTIONS:
                kind = ATTENTION_ACTIONS[action]
            elif it["kind"] == "file" and it["by_user"]:
                # A file the person came back to in a later month is attention, not just production.
                # Each file gives one type only, so two types always mean two different files.
                kind = "revisited" if self.is_revisited(it) else "own_file"
            else:
                continue
            chosen = it["by_user"] or not self.user_domain or not any(
                domain_of(cp) == self.user_domain for cp in it.get("counterparts") or [])
            days = self.item_days(it)
            for tok in set(self.clean(tokenize(stem(str(it.get("name") or ""))))):
                t = acc.setdefault(tok, {"types": set(), "days": set(), "chosen": False})
                t["types"].add(kind)
                t["chosen"] |= chosen
                t["days"] |= days
        result = [{
            "topic": tok,
            "signal_types": sorted(t["types"]),
            "months_active": len({month(d) for d in t["days"]}),
            "last_seen": max(t["days"]).isoformat() if t["days"] else None,
            "obligatory": not t["chosen"],
        } for tok, t in acc.items()]
        result.sort(key=lambda r: (-len(r["signal_types"]), -r["months_active"], r["topic"]))
        return result[:MAX_TOPICS]

    # recurring
    def period_of(self, gaps: list[int]) -> str | None:
        p = self.recurring_params
        ranges = {"weekly": p.get("weekly_days", [5, 9]), "monthly": p.get("monthly_days", [25, 35]),
                  "term": p.get("term_days", [120, 200])}
        deviation = p.get("max_interval_deviation", 0.25)
        median = statistics.median(gaps)
        if median <= 0 or any(abs(g - median) > deviation * median for g in gaps):
            return None
        return next((name for name, (lo, hi) in ranges.items() if lo <= median <= hi), None)

    def recurring(self) -> list[dict]:
        groups: dict[str, set[date]] = defaultdict(set)
        for it in self.signal:
            if not it["by_user"] or it.get("action") not in OUT_ACTIONS or it["kind"] not in {"message", "file"}:
                continue
            day, pat = item_day(it), pattern_of(str(it.get("name") or ""))
            words = pat.replace("#", " ").split()
            if len(self.clean(words)) < len(words):
                continue
            pat = clip(pat)
            if day and pat.replace("#", "").strip():
                groups[pat].add(day)
        result = []
        for pat, days in groups.items():
            ordered = sorted(days)
            if len(ordered) < 3:
                continue
            period = self.period_of([(b - a).days for a, b in zip(ordered, ordered[1:])])
            if period:
                result.append({"pattern": pat, "period": period, "occurrences": len(ordered),
                               "dates": [d.isoformat() for d in ordered]})
        result.sort(key=lambda r: (-r["occurrences"], r["pattern"]))
        return result

    # grouping, attention, weight, activity
    def own_files(self) -> list[dict]:
        return [it for it in self.signal if it["kind"] == "file" and it["by_user"]]

    def grouping(self) -> dict:
        files = [it for it in self.signal if it["kind"] == "file"]
        depths = [len(segments(it)) for it in files]
        loose = sum(1 for it in files if not segments(it) or segments(it)[0].lower() in PILE_DIRS)
        top = Counter(segments(it)[0] for it in files if segments(it))
        messages = [it for it in self.signal if it["kind"] == "message"]
        labels = {lab for it in messages for lab in user_labels(it)}
        labels |= {it["name"] for it in self.signal if it["kind"] == "label"}

        def pct(part: int, whole: int) -> float | None:
            return round(100 * part / whole, 1) if whole else None

        return {
            "avg_depth": round(sum(depths) / len(depths), 2) if depths else 0.0,
            "loose_files_pct": pct(loose, len(files)) or 0.0,
            "top_folders": [{"folder": f, "files": n} for f, n in top.most_common(TOP_FOLDERS)],
            "labels_used": len(labels),
            "labeled_pct": pct(sum(1 for it in messages if user_labels(it)), len(messages)),
            "inbox_pct": pct(sum(1 for it in messages if isinstance(it.get("path"), list)
                                 and any(str(p).lower() in INBOX_LABELS for p in it["path"])), len(messages)),
            "folder_count": sum(1 for it in self.signal if it["kind"] == "folder" and it["id"] != "."),
            "files": len(files),
            "messages": len(messages),
        }

    def attention(self) -> dict:
        months_by_id: dict[str, set[str]] = defaultdict(set)
        for it in self.own_files():
            for field in ("created", "modified"):
                d = parse_day(it.get(field))
                if d:
                    months_by_id[it["id"]].add(month(d))
        return {
            "starred": len({it["id"] for it in self.signal if it.get("action") == "starred"}),
            "viewed_not_owned": len({it["id"] for it in self.signal
                                     if it.get("action") == "viewed" and not it["by_user"]}),
            "repeated_modifications": sum(1 for m in months_by_id.values() if len(m) >= 2),
            "replied": sum(1 for it in self.signal if it.get("action") == "replied"),
        }

    def weight(self) -> dict:
        by_folder, by_ext = Counter(), Counter()
        for it in self.signal:
            size = it.get("size_bytes")
            if it["kind"] == "folder" or not isinstance(size, int):
                continue
            segs = segments(it)
            by_folder[segs[0] if segs else "(root)"] += size
            if it.get("ext"):
                by_ext[it["ext"]] += size
        return {"bytes_by_folder": dict(by_folder.most_common()), "bytes_by_ext": dict(by_ext.most_common())}

    def extensions(self) -> dict:
        own = Counter(it["ext"] for it in self.signal
                      if it.get("ext") and it["by_user"] and it["kind"] in {"file", "message"})
        return dict(own.most_common())

    def monthly_activity(self) -> dict:
        counts = Counter()
        for it in self.signal:
            day = item_day(it)
            if day and it["by_user"] and it["kind"] in {"message", "file"}:
                counts[month(day)] += 1
        return dict(sorted(counts.items()))

    def role_signals(self, relationships: dict, grouping: dict, tools: list[dict]) -> list[dict]:
        out = []
        if self.user_domain:
            out.append({"kind": "domain", "value": self.user_domain, "level": "N0"})
        out += [{"kind": "tool", "value": t["sender_or_app"], "level": "N0"} for t in tools[:5]]
        names = [clip(f["folder"]) for f in grouping["top_folders"][:5]
                 if len(self.clean(raw_words(f["folder"]))) == len(raw_words(f["folder"]))]
        if names:
            out.append({"kind": "folder_taxonomy", "value": ", ".join(names), "level": "N0"})
        third_party = [clip(z["path"].rsplit("/", 1)[-1]) for z in self.zones if z["kind"] == "third_party"]
        if third_party:
            out.append({"kind": "sensitive_zone", "value": ", ".join(third_party[:5]), "level": "N0"})
        contacts = relationships["contacts"]
        if contacts:
            threads = sum(c["initiated_by_user"] for c in contacts)
            sent = sum(c["sent"] for c in contacts)
            ratio = relationships["internal_external_ratio"]
            value = f"initiates {threads} threads, {sent} sends"
            if ratio is not None:
                value += f", {round(100 * ratio)}% internal"
            out.append({"kind": "recipient_pattern", "value": value, "level": "N1"})
        return out

    @staticmethod
    def is_revisited(it: dict) -> bool:
        """Created and modified in different months: the person came back to the file."""
        created, modified = parse_day(it.get("created")), parse_day(it.get("modified"))
        return bool(created and modified and month(created) != month(modified))

    def item_days(self, it: dict) -> set[date]:
        """The action date, plus both file dates, so a file worked on over time counts in each month."""
        days = {item_day(it)}
        if it["kind"] == "file":
            days |= {parse_day(it.get("created")), parse_day(it.get("modified"))}
        return {d for d in days if d}

    def run(self) -> dict:
        relationships = self.relationships()
        grouping = self.grouping()
        tools = [{"sender_or_app": k, "count": v} for k, v in self.tools.most_common()]
        result = {
            "environment": self.data["environment"],
            "env_type": self.env_type,
            "window": self.data["window"],
            "as_of": self.data["window"]["to"],
            "relationships": relationships,
            "tokens": self.tokens(),
            "topics": self.topics(),
            "recurring": self.recurring(),
            "extensions": self.extensions(),
            "grouping": grouping,
            "attention": self.attention(),
            "weight": self.weight(),
            "tools": tools,
            "role_signals": self.role_signals(relationships, grouping, tools),
            "monthly_activity": self.monthly_activity(),
            "sensitive_zones": self.zones,
            "noise_counts": dict(self.noise_counts),
            "warnings": {**self.warnings, "fields": dict(self.warnings["fields"])},
        }
        self.flags["suppressed_sensitive_terms"] = len(self.suppressed)
        self.flags["suppressed_person_names"] = len(self.person_names)
        result["flags"] = self.flags
        return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("signals")
    ap.add_argument("--out", help="default: <input name>.aggregate.json next to the input")
    ap.add_argument("--rules", default=str(DEFAULT_RULES), help="default: ../assets/rules.json")
    ap.add_argument("--defaults", default=str(DEFAULT_DEFAULTS), help="default: scripts/defaults.json")
    args = ap.parse_args(argv)

    src = Path(args.signals)
    out = Path(args.out) if args.out else src.with_name(src.name.removesuffix(".json") + ".aggregate.json")
    try:
        data = load(src)
        rules = load_rules(Path(args.rules))
        free_mail = load_free_mail(Path(args.defaults))
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    result = Aggregator(data, rules, free_mail).run()
    try:
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        print(f"error: cannot write {out}: {exc}", file=sys.stderr)
        return 2
    w = result["warnings"]
    print(f"{result['environment']}: {len(result['tokens'])} tokens, "
          f"{len(result['relationships']['contacts'])} contacts, {len(result['recurring'])} recurring, "
          f"{sum(result['noise_counts'].values())} noise, {w['items_missing_optional']} items with warnings -> {out}",
          file=sys.stderr)
    if result["flags"]["possible_injection"]:
        print(f"warning: {result['flags']['possible_injection']} items look like a prompt injection and were "
              f"left out. Report them to the person.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
