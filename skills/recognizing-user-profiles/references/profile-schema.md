# Profile schema

The exact format of `profiles/profile-<environment>.md`, of its history, of the `/profile-update` diff, and of `profiles/suggestions-<environment>.md`. The blank template is `assets/profile-template.md`.

How each line is inferred is in `inference-rules.md`. What must never be written is in `privacy.md`.

## Contents

- [Frontmatter](#frontmatter)
- [Sections](#sections)
- [Writing rules](#writing-rules)
- [Statuses](#statuses)
- [History](#history)
- [Update diff](#update-diff)
- [Suggestions file](#suggestions-file)
- [Example](#example)

## Frontmatter

| Field | Content |
|---|---|
| `environment` | The environment identifier: `email-<account>`, `cloud-<provider>-<account>` or `local-<folder>`. |
| `env_type` | `email`, `cloud` or `local`. |
| `profile_type` | `work`, `education`, `personal` or `mixed`. A starting point only. Lines in the body always override it. |
| `language` | The language the person uses most in this environment, as an ISO 639-1 code such as `es`. Write the profile lines in this language. |
| `created` | Date of the first confirmed version, `YYYY-MM-DD`. |
| `updated` | Date of the latest confirmed version. `/profile-update` reads it to decide what to scan. |
| `window` | `from` and `to` of the latest scan, `YYYY-MM-DD`. |
| `rules_version` | The `version` of `assets/rules.json` used for the latest scan. This tells you whether a line was inferred under older rules. |

## Sections

Write the sections in this order, each as a table with exactly these columns. Leave a section with its header row only when it has no lines. An empty section says "nothing found". A missing section says nothing.

| Section | Columns |
|---|---|
| Identity | Role · Organization or institution · Stage · Since · Tag |
| Projects / Courses | Name · Status · Period · Signals · Where it lives · Last seen · Tag |
| Focus areas | Area · Signals · Tag |
| Interests | Topic · Scope · Type · Signals · Use when organizing · Last seen · Tag |
| Key contacts | Name or role · Institutional address · Relationship · Why it matters · Tag |
| Responsibilities and rhythms | Task or calendar · Period · Signals · Tag |
| Organizing style | Style · Evidence · Tag |
| Sensitive zones | Path or label · Data type |
| Rejected | Rejected line · Date |

Column values:

- Scope: `professional`, `academic` or `personal`.
- Type: `stable` or `temporary`.
- Period: `YYYY-MM → YYYY-MM`, or `YYYY-MM →` while the line is still open. For rhythms, the period is `weekly`, `monthly` or `per term`.
- Last seen and Since: `YYYY-MM-DD` or `YYYY-MM`.
- Signals: a short summary of the evidence, such as "label + 14 sent subjects". Write no item content.
- Where it lives: the folder or label where the items are kept.
- Use when organizing: a hint for other skills, such as "keep under label Reading".
- Organizing style, Evidence: depth, loose files, inbox size.
- Sensitive zones, Data type: the kind of data only, such as "student grades". Never content or names.
- Sensitive zones, Path or label: the location of a third-party zone, or `sha256:<16 hex digits>` for a zone of the person's own excluded data, so the category is never written (see `privacy.md`).
- Rejected line: the section and the first cell, such as `Interests › Photography`.

## Writing rules

- Write one claim per row. A row that says two things cannot be confirmed or rejected in one answer.
- End every row with its tag: `[EVIDENCE: source]`, `[NEEDS VALIDATION: reason]` or `[NEEDS CLARIFICATION: question]`. Sensitive zones and Rejected have no tag, because they are records, not inferences.
- Keep the first cell unique within its section. Diffs, suggestions and Rejected point to a line as `Section › first cell`, for example `Projects / Courses › Thesis`. `scripts/profile_io.py` builds and reads this format, and parses profiles for the other scripts.
- Use only the statuses below.
- Keep the profile under about 300 lines (`default`, change it in this section). Other skills load the whole profile, so a long one costs them context.
- When it grows past the limit, summarize closed and inactive lines older than 12 months (`default`, change it in this section) in one row per year. For example: name `2024: 3 closed courses`, status `closed`, period `2024-01 → 2024-12`. The full rows stay in `profiles/history/`.

## Statuses

| Status | Where | Meaning |
|---|---|---|
| `active` | Status column of Projects / Courses | Recent activity |
| `paused` | Status column of Projects / Courses | No recent activity, not finished |
| `closed` | Status column of Projects / Courses | Finished |
| `inactive` | Status column of Projects / Courses, or `(inactive)` after the first cell in other sections | No signal past the limit in `inference-rules.md` |
| `discarded` | Implied for every row in Rejected | The person said no. Do not propose it again |

## Rendering and writing

`scripts/render_profile.py` produces the draft and the diff in these formats, so nobody builds the tables by hand.

- `draft` mode reads `candidates-<environment>.json`, optionally the aggregate and the current profile, and writes `profile-<environment>.draft.md` and, when a profile exists, `profile-<environment>.diff.md`. It never writes inside `profiles/`. Cells the scripts cannot know are written as `—` for Claude and the person to fill.
- `write` mode runs only after the person confirms. It moves the current profile to `history/` as described below, writes the draft as the new profile, and deletes the working files it is given. It refuses a draft that still holds the role placeholder, or whose `environment` does not match the profile name.

## History

- Before writing a confirmed new version, move the current file to `profiles/history/profile-<environment>_YYYY-MM-DD.md`, using the date of its own `updated` field.
- If that file name already exists, add `_2`, `_3` and so on. A second update on the same day must not overwrite the first.
- Never edit or delete files in `history/`. They are the undo.
- To restore a version, copy it back as a new version after the person confirms. The current file moves to `history/` as usual.

## Update diff

`/profile-update` shows the proposed changes in one table before writing:

```markdown
| Change | Line | Evidence |
|---|---|---|
| added | Projects / Courses › Data Mining (IS402): active, 2026-08 → | Label "IS402" + 9 sent subjects in Sep–Nov |
| changed | Organizing style › filer → mixed | 41% of messages left in inbox, up from 12% |
| closed | Projects / Courses › Thermodynamics II | Label renamed "Archivo/Termo II", no mail since 2026-06 |
| inactive | Interests › Chess club | No signal since 2025-10 |
| removed | Key contacts › Lab coordinator | Rejected by the person on 2026-11-20 |
```

- `added`: a new line. `changed`: a value changed. Write `old → new` in Line. `closed` and `inactive`: a status change. `removed`: a line the person rejected, moved to Rejected.
- Never remove a line for lack of signal. Lack of signal gives `inactive`.

## Suggestions file

Other skills append corrections by use to `profiles/suggestions-<environment>.md`. They never edit the profile itself.

```markdown
---
environment: email-ana@uni.example
---

| Date | Skill | Item | Line | Correction | Status |
|---|---|---|---|---|---|
| 2026-11-18 | organizing-email | msg-18d0a2f1 | Projects / Courses › Data Mining (IS402) | Where it lives: label "IS402" → "Courses/IS402" | pending |
| 2026-11-21 | organizing-email | msg-18d1c9b0 | Projects / Courses › Data Mining (IS402) | Where it lives: label "IS402" → "Courses/IS402" | pending |
```

- Item: the item's `id` as it appears in `signals-<environment>.json`. Never a subject, snippet or content.
- Line: `Section › first cell`, or `new` when the correction proposes a line that does not exist.
- Status: `pending`, or `declined` when the person said no. `/profile-update` removes applied rows. When to propose a change is in `validation.md`.

## Example

A fictitious student profile in an email environment.

```markdown
---
environment: email-laura.rios@est.uni.example
env_type: email
profile_type: education
language: es
created: 2026-03-02
updated: 2026-11-28
window:
  from: 2026-06-01
  to: 2026-11-28
rules_version: 1
---

# Profile: email-laura.rios@est.uni.example

## Identity

| Role | Organization or institution | Stage | Since | Tag |
|---|---|---|---|---|
| Undergraduate student, Chemical Engineering | Universidad Ejemplo | Final year, thesis | 2022-02 | [EVIDENCE: signature (N3) + student domain + LMS notifications] |
| Teaching assistant | Department of Chemical Engineering | — | 2026-08 | [NEEDS VALIDATION: label "Monitoría" and one course list only] |

## Projects / Courses

| Name | Status | Period | Signals | Where it lives | Last seen | Tag |
|---|---|---|---|---|---|---|
| Thesis | active | 2026-02 → | Label + 23 sent subjects + replies from advisor | Label "Tesis" | 2026-11-25 | [EVIDENCE: label and sent subjects across 9 months] |
| Data Mining (IS402) | active | 2026-08 → | Label + LMS notifications | Label "IS402" | 2026-11-20 | [EVIDENCE: label and sent subjects across 4 months] |
| Student chapter newsletter | paused | 2026-03 → | 6 sent subjects | No label | 2026-08-30 | [NEEDS VALIDATION: one source only] |
| Thermodynamics II | closed | 2026-02 → 2026-06 | Label renamed "Archivo/Termo II" | Label "Archivo/Termo II" | 2026-06-12 | [EVIDENCE: closure signal + no mail since June] |

## Focus areas

| Area | Signals | Tag |
|---|---|---|
| — | Thesis subjects too generic to tell | [NEEDS CLARIFICATION: Which area of chemical engineering does your thesis focus on?] |

## Interests

| Topic | Scope | Type | Signals | Use when organizing | Last seen | Tag |
|---|---|---|---|---|---|---|
| Renewable energy | academic | stable | Starred newsletters + replies to seminar invitations | Keep under label "Lecturas" | 2026-11-10 | [EVIDENCE: starred and replied across 6 months] |
| Chess club (inactive) | personal | temporary | Club mailing list replies | — | 2025-10-04 | [EVIDENCE: replies in 2025] |

## Key contacts

| Name or role | Institutional address | Relationship | Why it matters | Tag |
|---|---|---|---|---|
| Thesis advisor | advisor@uni.example | Supervisor | Reviews every thesis chapter | [NEEDS VALIDATION: approve storing this contact] |

## Responsibilities and rhythms

| Task or calendar | Period | Signals | Tag |
|---|---|---|---|
| Thesis progress report to advisor | monthly | 6 sent messages "Avance tesis", one per month | [EVIDENCE: 6 occurrences, regular gaps] |
| Academic semester calendar | per term | Activity peaks in Feb–Jun and Aug–Nov | [EVIDENCE: two terms in window] |

## Organizing style

| Style | Evidence | Tag |
|---|---|---|
| filer | 7 labels in use, 68% of messages labeled, inbox under 20 messages | [EVIDENCE: labeled share and inbox size] |

## Sensitive zones

| Path or label | Data type |
|---|---|
| Label "Monitoría/Notas" | student grades |

## Rejected

| Rejected line | Date |
|---|---|
| Interests › Photography | 2026-09-10 |
```
