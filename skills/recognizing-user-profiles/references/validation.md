# Validation

How to validate a profile without interviewing the person. Use two mechanisms: confirm only what is doubtful, and learn from corrections by use.

How lines and confidence levels are inferred is in `inference-rules.md`. The line, Rejected and suggestions formats are in `profile-schema.md`.

Every number marked `default` can be changed in `assets/rules.json`, in the `params` of rule R-VALIDATION.

## Contents

- [Confirm only what is doubtful](#confirm-only-what-is-doubtful)
- [Correction by use](#correction-by-use)
- [Explaining a line](#explaining-a-line)
- [What not to do](#what-not-to-do)

## Confirm only what is doubtful

### What to ask

- Ask about lines tagged `[NEEDS VALIDATION]` and `[NEEDS CLARIFICATION]`.
- Show `[EVIDENCE]` lines for review, but do not ask about them. The evidence already supports them, and asking would turn validation into an interview.

### Priority

Ask in this order, because each section frames the next ones:

1. Identity
2. Projects / Courses
3. Key contacts
4. Interests
5. All other sections

Within a section, ask `[NEEDS CLARIFICATION]` lines first, because they fill a gap. Then ask `[NEEDS VALIDATION]` lines, most recently seen first.

### Format

- Ask at most 5 questions per round (`default`, `max_questions_per_round`).
- Write one line per question, with the evidence in a few words in brackets. The person can judge the claim without opening anything.
- Write `[NEEDS VALIDATION]` lines as yes or no questions.
- Write `[NEEDS CLARIFICATION]` lines as short open questions, because no evidence exists to guess from.
- Number the questions, so the person can answer "1 yes, 2 no, 3 it's Atlas II".

Examples:

1. Are you still in project Atlas? (last seen 2026-08, 3 sent threads)
2. Are you a teaching assistant in Chemical Engineering? (label "Monitoría", one course list)
3. May I store your thesis advisor, advisor@uni.example, as a key contact? (7 reciprocal threads in 90 days)
4. Is renewable energy a lasting interest of yours? (starred and replied over 6 months)
5. Which area of chemical engineering does your thesis focus on? (subjects too generic to tell)

### Answers

| Answer | Action |
|---|---|
| Yes | Replace the tag with `[EVIDENCE: user]`. Keep the values. |
| No | Remove the line and add it to Rejected with today's date. For a contact, record only `Key contacts › <name or role>`, never the address. |
| Correction, such as "partly" or "it's Atlas II" | Rewrite the line with the person's version and tag it `[EVIDENCE: user]`. Show the rewritten line in the result. |
| No answer, "skip" or "don't know" | Leave the line exactly as it is. |

- Save only after the answers arrive, and keep the previous version in `history/` as `profile-schema.md` describes.
- End the round with the result: lines confirmed, rejected, corrected and still pending.

## Correction by use

### When it counts

A correction by use happens when another skill classified an item using the profile, and the person changed the result. For example:

- They moved a file the skill had placed under a project into another project.
- They removed a label the skill had applied.
- They rejected a suggested folder.

It does not count when the person changes an item that the skill handled without using the profile. Such a correction says nothing about the profile.

### Where it is recorded

The other skill appends a row to `profiles/suggestions-<environment>.md`, in the format given in `profile-schema.md`. It never edits the profile.

### Threshold

- Propose a change when at least 2 pending corrections (`default`, `min_corrections`) point to the same line with the same change.
- The corrections must come from different items. Two corrections of the same item count as one.
- Corrections that point to the same line with different changes do not add up. Each counts toward its own change only.
- Propose the change as a diff row in `/profile-update`, or as a yes or no question in `/profile-validate`. Example: "Should IS402 live under label Courses/IS402? (moved there twice, 2026-11-18 and 2026-11-21)".
- Yes: apply the change, tag the line `[EVIDENCE: user]`, and let `/profile-update` remove the applied rows. No: set those rows to `declined`.

A single correction changes nothing. It may be an exception, and the profile must not follow every exception.

## Explaining a line

When the person asks why a line exists ("why does it say this?"), show:

```
Projects / Courses › Thesis
Evidence:    label "Tesis" + 23 sent subjects + replies from advisor
Rule:        R-PROJECT (status: R-ACTIVE)
Confidence:  high, [EVIDENCE]
Last signal: 2026-11-25
```

| Section | Rule |
|---|---|
| Identity | R-ROLE |
| Projects / Courses | R-PROJECT, and for status R-ACTIVE, R-STATUS or R-DECAY |
| Key contacts | R-CONTACT-KEY |
| Interests | R-INTEREST-STABLE |
| Responsibilities and rhythms | R-RECURRING |
| Organizing style | R-STYLE |

- For a line tagged `[EVIDENCE: user]`, write "confirmed by you" as the rule, and give the date of the version that first holds that tag.
- If a line's evidence was never recorded, say so, and offer to validate the line.
- Explaining is read only. Change nothing unless the person asks for a change.

## What not to do

- Do not repeat a question the person answered "no". The no is recorded in Rejected.
- Do not propose a line from Rejected again, unless new and strong evidence exists. That means evidence dated after the rejection that meets high confidence on its own. When you do, say that it was rejected before and when.
- Do not change lines the person did not answer.
- Do not ask about topics that `privacy.md` excludes, not even to confirm.
