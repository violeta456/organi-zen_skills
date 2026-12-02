# Recognition targets

What to recognize about the person in an environment, beyond the profile type: role, stage, focus, projects and courses, interests, key contacts, organizing style, and responsibilities and rhythms. Each target names the profile section it fills and the dimensions that feed it.

The dimensions are defined in `profile-dimensions.md`. The signals for each environment are in `signals-email.md`, `signals-local.md` and `signals-cloud.md`. Thresholds are in `inference-rules.md`. The column formats are in `profile-schema.md`. What must never be recognized is in `privacy.md`.

## Contents

- [Profile type](#profile-type)
- [Who infers what](#who-infers-what)
- [Targets](#targets)
- [Order of recognition](#order-of-recognition)
- [Describe, never judge](#describe-never-judge)
- [Sources](#sources)

## Profile type

Set `profile_type` in Phase 1 as a starting hypothesis, from N0 structure only: label and folder names, the account domain, the tools that send mail. It tells you where to look first. It never decides a line, and lines in the body always override it.

| Type | Look first for | Typical calendar |
|---|---|---|
| `education` | Courses, thesis or final project, advisors, study groups | Academic terms, exam periods |
| `work` | Clients, projects, teams, reports, supervisors | Fiscal year, quarters, weekly meetings |
| `personal` | Household administration, hobbies, family logistics, within the limits of `privacy.md` | Bills, renewals, seasons |
| `mixed` | Each of the above, by area. Common in a personal account also used for study or freelance work | Several calendars at once |

When the structure points to two types with similar weight, choose `mixed`. Choosing one would hide the other area.

## Who infers what

Some cells come from a rule in `scripts/apply_rules.py`. The rest need judgment: Claude proposes them from the candidates, always as `[NEEDS VALIDATION]` or `[NEEDS CLARIFICATION]`, and the person decides. Every target below repeats this in its "Inferred by" line.

| Target | Script rule | Claude, validated by the person |
|---|---|---|
| Role | R-ROLE gathers the signals and decides the confidence | Names the function, the organization and since when |
| Stage | — | All of it |
| Focus | — | All of it, from the project candidates |
| Projects and courses | R-PROJECT, R-ACTIVE, R-STATUS, R-DECAY | Where it lives |
| Interests | R-INTEREST-STABLE, R-DECAY | Scope and "Use when organizing" |
| Key contacts | R-CONTACT-KEY, R-DECAY | Name or role, relationship and why it matters |
| Organizing style | R-STYLE | Naming habits, and a description per area when areas differ |
| Responsibilities and rhythms | R-RECURRING, R-DECAY | Term or fiscal calendars that no repeated name shows |
| Sensitive zones | `inventory_local.py` and `aggregate_signals.py` mark them | The kind of data, never its content |

## Targets

### Role

- Question: in what capacity does the person act here?
- Section: Identity. Columns: role, organization or institution, since.
- Fed by: relationships (who they write to and who answers), grouping (the folder or label taxonomy), production (the file types of their trade).
- Recognize a function, such as "undergraduate student" or "accounts payable analyst", not a job title copied from a signature.
- Write one row per role. A student who is also a teaching assistant has two rows, because each can be confirmed or rejected on its own.
- Never infer a role from one signal. A university domain alone fits a student, a professor and an administrator.
- Inferred by: R-ROLE counts the signal kinds and sets the confidence. Claude names the role, because no rule can turn a domain and a folder taxonomy into a function. A signature read at N3 enters through `apply_rules.py --signature`.

### Stage

- Question: where is the person within their role?
- Section: Identity. Column: stage.
- Fed by: time (when areas appeared or stopped), production (what changed in what they make).
- Examples: first year, thesis stage, onboarding in a new job, closing a contract, transition between roles.
- A stage is a phase of the role, not of the person's life. Never infer age, family status or health from it.
- Inferred by: Claude only, as `[NEEDS VALIDATION]`. No rule produces it.

### Focus

- Question: what subject does the work concentrate on, across projects?
- Section: Focus areas.
- Fed by: vocabulary shared by several projects or courses, and file types that repeat across them.
- A focus area is wider than a project and lasts longer. For example, "catalysis" spans a thesis, a lab course and a seminar.
- No rule in `assets/rules.json` produces focus areas. Propose them from the project candidates, always as `[NEEDS VALIDATION]`. When the projects share no vocabulary, ask a `[NEEDS CLARIFICATION]` question instead.
- Inferred by: Claude only.

### Projects and courses

- Question: which bounded efforts does the person work on?
- Section: Projects / Courses.
- Fed by: production, grouping and time together. Weight adds the project's share of stored space to its evidence, without changing its confidence.
- A project or course has a beginning and, sooner or later, an end. That is what separates it from a focus area or a responsibility.
- A course belongs to an academic term and has a code or a course word. Everything else is a project.
- Inferred by: R-PROJECT (the line and whether it is a course), R-ACTIVE and R-STATUS (status), R-DECAY (inactive). Claude fills "Where it lives".

### Interests

- Question: what does the person follow by choice?
- Section: Interests.
- Fed by: attention, more than production.
- An interest is chosen. Material the person has to read for a course or a job is an obligation, not an interest.
- Scope: `professional`, `academic` or `personal`. Type: `stable` or `temporary`.
- Fill "Use when organizing" with a concrete hint for other skills, such as "keep newsletters on this topic under label Reading".
- Never propose an interest in a category that `privacy.md` excludes.
- Inferred by: R-INTEREST-STABLE (the line, stable or temporary). Claude fills Scope and "Use when organizing".

### Key contacts

- Question: who does the person actually work with?
- Section: Key contacts.
- Fed by: relationships, and reciprocity above all.
- Name the relationship, such as supervisor, peer, client, student or provider, and why the contact matters for organizing, such as "reviews every thesis chapter".
- What may be stored about a contact is decided in `privacy.md`.
- Inferred by: R-CONTACT-KEY (who, from reciprocity). Claude proposes the relationship and why it matters, and the person approves storing the contact. Local folders have no contacts, because they keep no address metadata.

### Organizing style

- Question: how does the person keep and find things here?
- Section: Organizing style.
- Fed by: grouping.
- Filer: files items into a structure soon after they arrive, and keeps the inbox or the desktop nearly empty.
- Piler: keeps items in visible piles by recency or location, using them as reminders. Location carries meaning, so a pile is not disorder ([Malone, 1983](https://doi.org/10.1145/357423.357430)).
- Searcher: keeps little structure and finds items through search. This works: people who do not file find email about as well as those who do ([Whittaker et al., CHI 2011](https://doi.org/10.1145/1978942.1979457)).
- Style differs by tool and by area, and changes over time. Email users range from frequent filers to people who clean up every few months to people who never file ([Whittaker and Sidner, CHI 1996](https://www.chi1996.chistatic.hosting.acm.org/proceedings/papers/Whittaker/sw_txt.html)). When areas differ, describe each one.
- Inferred by: R-STYLE (filer, piler, searcher or mixed). Claude adds naming habits and the per-area description.

### Responsibilities and rhythms

- Question: what does the person have to do again and again, and on what calendar?
- Section: Responsibilities and rhythms.
- Fed by: time.
- A responsibility is a recurring task, such as a monthly report or weekly meeting minutes. A rhythm is a calendar that shapes the work, such as academic terms or the fiscal year.
- Unlike a project, a responsibility has no planned end.
- Inferred by: R-RECURRING (tasks repeated under the same name pattern). Claude adds calendars, such as academic terms, that no repeated name shows.

### Sensitive zones

- Recognize where third-party or sensitive data is kept, never what it says. How to mark it is in `privacy.md`.

## Order of recognition

Recognize the targets in this order, because each one frames the next:

1. Profile type, as a hypothesis.
2. Role and stage.
3. Projects and courses.
4. Focus areas, derived from the projects.
5. Key contacts.
6. Interests, once projects are known, so that work topics are not mistaken for interests.
7. Responsibilities and rhythms.
8. Organizing style.

## Describe, never judge

- Write what the person does, not what they should do. "Piler, desktop used as a reminder area" is a description. "Disorganized" is a judgment.
- Do not recognize personality, productivity, age, gender or any category in `privacy.md`. None of them helps organize files, and all of them can harm.

## Sources

- Malone, T. W. (1983). How do people organize their desks? Implications for the design of office information systems. *ACM Transactions on Office Information Systems* 1(1). [doi:10.1145/357423.357430](https://doi.org/10.1145/357423.357430)
- Whittaker, S. and Sidner, C. (1996). Email overload: exploring personal information management of email. *CHI '96*. [ACM proceedings](https://www.chi1996.chistatic.hosting.acm.org/proceedings/papers/Whittaker/sw_txt.html)
- Whittaker, S., Matthews, T., Cerruti, J., Badenes, H. and Tang, J. (2011). Am I wasting my time organizing email? A study of email refinding. *CHI 2011*. [doi:10.1145/1978942.1979457](https://doi.org/10.1145/1978942.1979457)
