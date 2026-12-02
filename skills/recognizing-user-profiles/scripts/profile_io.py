"""Read profile files and build line references, shared by apply_rules.py and render_profile.py.

The format is in references/profile-schema.md. A line is referred to as `Section › first cell`
in diffs, suggestions and the Rejected section, so that format lives here only.
"""

from __future__ import annotations

import re
from pathlib import Path

LINE_SEPARATOR = "›"


def line_ref(section: str, value: str) -> str:
    """`Projects / Courses › Thesis`: how diffs, suggestions and Rejected point to a line."""
    return f"{section} {LINE_SEPARATOR} {value}"


def split_line_ref(text: str) -> tuple[str, str]:
    """Inverse of line_ref. Text without the separator gives an empty section."""
    section, sep, key = str(text).partition(LINE_SEPARATOR)
    return (section.strip(), key.strip()) if sep else ("", section.strip())


def parse_profile(path: Path) -> tuple[dict, dict[str, list[dict]]]:
    """Frontmatter as a flat dict, and rows per section keyed by column header.

    Raises OSError when the file cannot be read; callers report it in their own way.
    """
    text = Path(path).read_text(encoding="utf-8")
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
