# Profile dimensions

Read every environment through the same six dimensions. They are the lenses of Phase 1: they say where to look in each environment before anything is collected. The file format that collection writes is in `signals-format.md`.

What each dimension says about the person is in `recognition-targets.md`. Signals, noise and weights for each environment are in `signals-email.md`, `signals-local.md` and `signals-cloud.md`. Thresholds are in `inference-rules.md`.

## Contents

- [The six dimensions](#the-six-dimensions)
- [Summary table](#summary-table)
- [Which environment answers each dimension best](#which-environment-answers-each-dimension-best)

## The six dimensions

### production — what did they create or choose?

Shows what the person makes and their trade: the work they actually do, not the work that reaches them.

- Email: messages they sent.
- Local: files they created or modified outside Downloads.
- Cloud: files with `ownedByMe` and `modifiedByMe`.

### attention — what do they come back to?

Shows what matters right now, including topics they follow without producing anything.

- Email: messages they read and replied to.
- Local: files they modified many times.
- Cloud: `viewedByMeTime`, `starred`.

### grouping — how do they order it?

Shows their organizing style and the categories they think in, such as projects, courses or clients.

- Email: labels, or folders and categories in Outlook.
- Local: the folder tree and how folders are named.
- Cloud: folders and shared drives.

### relationships — with whom?

Shows their role through the people and institutions they work with.

- Email: recipients who also write back.
- Local: none. No address metadata exists, and the scripts remove person names from file and folder names on purpose (`privacy.md`), so a local profile has no Key contacts.
- Cloud: owners, sharing user and permissions on files.

### time — when, and how regularly?

Shows rhythms, stage and calendar: deadlines, terms, recurring tasks, and when a project started or stopped.

- Email: send dates.
- Local: modification dates.
- Cloud: `createdTime`, `modifiedByMeTime`.

### weight — what do they keep, even if it takes up space?

Shows what they value enough to store. It never makes a line on its own: R-PROJECT adds a project folder's share of the stored space to that project's evidence, so the person sees how much it weighs (`inference-rules.md`).

- Email: size of messages with their attachments, by label.
- Local: file and folder sizes.
- Cloud: `quotaBytesUsed`.

## Summary table

| Dimension | Email | Local | Cloud |
|---|---|---|---|
| production | Sent mail | Files created or modified outside Downloads | `ownedByMe` + `modifiedByMe` |
| attention | Read and replied | Repeated modifications | `viewedByMeTime`, `starred` |
| grouping | Labels | Folder tree and names | Folders, shared drives |
| relationships | Recipients who write back | None | Owners, sharing user, permissions |
| time | Send dates | Modification dates | `createdTime`, `modifiedByMeTime` |
| weight | Message and attachment size, by label | Size | `quotaBytesUsed` |

## Which environment answers each dimension best

Weigh each environment's lines by what it can actually see. Never fill one environment's profile with another's evidence, because each profile stays independent.

- Email gives the strongest relationships and role signals. Address domains, signatures and recipients who write back say who the person works with and in what capacity.
- Local gives the strongest production, trade and organizing style signals. The folder tree is fully the person's own, and nothing in it is noise from others.
- Cloud is mixed. It shows production and attention through ownership and view fields, and relationships through sharing, but files that others share add noise.
