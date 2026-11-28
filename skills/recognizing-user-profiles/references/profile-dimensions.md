# Profile dimensions

Read every environment through the same six dimensions. Record what you collect in one common format, `signals-<environment>.json`, so the scripts work the same for email, local and cloud.

What each dimension says about the person is in `recognition-targets.md`. Signals, noise and weights for each environment are in `signals-email.md`, `signals-local.md` and `signals-cloud.md`. Thresholds are in `inference-rules.md`.

## Contents

- [The six dimensions](#the-six-dimensions)
- [Summary table](#summary-table)
- [Which environment answers each dimension best](#which-environment-answers-each-dimension-best)
- [`signals-<environment>.json`](#signals-environmentjson)
  - [Example](#example)
  - [Top-level fields](#top-level-fields)
  - [Item fields](#item-fields)
  - [Fields added by a collector](#fields-added-by-a-collector)
  - [Noise reasons](#noise-reasons)
  - [Rules](#rules)
  - [Fields by dimension](#fields-by-dimension)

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
- Local: almost none. At most, folder or file names that mention a person or an institution. No address metadata exists.
- Cloud: owners, sharing user and permissions on files.

### time — when, and how regularly?

Shows rhythms, stage and calendar: deadlines, terms, recurring tasks, and when a project started or stopped.

- Email: send dates.
- Local: modification dates.
- Cloud: `createdTime`, `modifiedByMeTime`.

### weight — what do they keep, even if it takes up space?

Shows what they value enough to store.

- Email: attachments they saved.
- Local: file and folder sizes.
- Cloud: `quotaBytesUsed`.

## Summary table

| Dimension | Email | Local | Cloud |
|---|---|---|---|
| production | Sent mail | Files created or modified outside Downloads | `ownedByMe` + `modifiedByMe` |
| attention | Read and replied | Repeated modifications | `viewedByMeTime`, `starred` |
| grouping | Labels | Folder tree and names | Folders, shared drives |
| relationships | Recipients who write back | Almost none: names only | Owners, sharing user, permissions |
| time | Send dates | Modification dates | `createdTime`, `modifiedByMeTime` |
| weight | Saved attachments | Size | `quotaBytesUsed` |

## Which environment answers each dimension best

Weigh each environment's lines by what it can actually see. Never fill one environment's profile with another's evidence, because each profile stays independent.

- Email gives the strongest relationships and role signals. Address domains, signatures and recipients who write back say who the person works with and in what capacity.
- Local gives the strongest production, trade and organizing style signals. The folder tree is fully the person's own, and nothing in it is noise from others.
- Cloud is mixed. It shows production and attention through ownership and view fields, and relationships through sharing, but files that others share add noise.

## `signals-<environment>.json`

Connectors and `scripts/inventory_local.py` write this file. `scripts/aggregate_signals.py` and `scripts/apply_rules.py` read it.

### Example

```json
{
  "environment": "email-ana@uni.edu",
  "env_type": "email",
  "collected_at": "2026-11-28T10:15:00-05:00",
  "window": {"from": "2026-06-01", "to": "2026-11-28"},
  "sampled": false,
  "items": [
    {
      "id": "lbl-Thesis",
      "kind": "label",
      "name": "Thesis",
      "path": [],
      "ext": null,
      "created": null,
      "modified": null,
      "by_user": true,
      "action": null,
      "counterparts": [],
      "thread_id": null,
      "size_bytes": null,
      "noise": null
    },
    {
      "id": "msg-18c2f0a1",
      "kind": "message",
      "name": "Chapter 3 draft for review",
      "path": ["Thesis"],
      "ext": "pdf",
      "created": "2026-10-14T09:32:00-05:00",
      "modified": null,
      "by_user": true,
      "action": "sent",
      "counterparts": ["advisor@uni.edu"],
      "thread_id": "thr-77a1",
      "size_bytes": 482133,
      "noise": null
    },
    {
      "id": "msg-18c31b9e",
      "kind": "message",
      "name": "Re: Chapter 3 draft for review",
      "path": ["Thesis"],
      "ext": null,
      "created": "2026-10-15T16:05:00-05:00",
      "modified": null,
      "by_user": false,
      "action": "received",
      "counterparts": ["advisor@uni.edu"],
      "thread_id": "thr-77a1",
      "size_bytes": 12840,
      "noise": null
    },
    {
      "id": "msg-18c40c77",
      "kind": "message",
      "name": "Your weekly digest",
      "path": ["CATEGORY_UPDATES"],
      "ext": null,
      "created": "2026-10-16T06:00:00-05:00",
      "modified": null,
      "by_user": false,
      "action": "received",
      "counterparts": ["platform.com"],
      "thread_id": "thr-90c4",
      "size_bytes": 35210,
      "noise": "bulk"
    }
  ]
}
```

### Top-level fields

All are required.

- `environment`: the environment identifier from SKILL.md, such as `email-<account>`, `cloud-<provider>-<account>` or `local-<folder>`.
- `env_type`: `email`, `local` or `cloud`. It tells the scripts which weights to use.
- `collected_at`: when collection ended, as ISO 8601 with time zone.
- `window`: the first and last day scanned, as `YYYY-MM-DD`. The summary reports it as the window scanned.
- `sampled`: `true` if you sampled by month because the volume went over the limit in `signals-<environment>.md`. The summary must say so.
- `items`: one entry per observed action, folder or label.

Optional:

- `errors`: problems that did not stop collection, as a list of `{"path", "type", "detail"}`. `scripts/inventory_local.py` writes `permission_denied`, `vanished`, `path_too_long`, `loop`, `link_not_followed`, `cloud_synced_root` and `os_error`. Report them in the summary.

### Item fields

| Field | Required | Content |
|---|---|---|
| `id` | yes | Stable ID from the source: message ID, file ID, or path relative to the environment root. |
| `kind` | yes | `message`, `file`, `folder` or `label`. |
| `name` | yes | The subject, file name or label name. |
| `path` | yes | For files and folders, the parent folder path as a string with `/`, relative to the environment root. For messages, the list of labels or folders. For labels, the list of parent labels. Use `""` or `[]` at the root. |
| `ext` | no | The file extension in lowercase, or the first attachment's extension for a message. `null` if there is none. |
| `created` | no | ISO 8601. The creation time for a file, or the send or receive time for a message. `null` where the system does not keep creation times, as on most Linux file systems. |
| `modified` | no | ISO 8601. The time of the action for any other action: the last modification, view or star. |
| `by_user` | yes | `true` if the person did the action or owns the item. `false` for received mail, files shared with them, files in Downloads, and local files copied in with a modification date older than their creation date. |
| `action` | yes | `sent`, `received`, `replied`, `created`, `modified`, `viewed`, `shared_with_me` or `starred`. `null` for folders and labels. |
| `counterparts` | yes | Addresses or domains involved. Use `[]` when there are none. What may be kept is in `privacy.md`. |
| `thread_id` | no | Email conversation ID, used to tell recipients who write back from one-way mail. |
| `size_bytes` | no | Size of the message with attachments, or of the file (`quotaBytesUsed` in cloud). For a folder, the total size of the files directly inside it. |
| `noise` | yes | `null` for signal, or the reason the item is noise. |

Write fields marked "no" as `null` rather than leaving them out, so every item has the same shape. `scripts/aggregate_signals.py` still processes an item that leaves one out, and counts it in `warnings`. An item that lacks a required field stops it with an error.

### Fields added by a collector

A collector may add fields for its environment. The scripts ignore fields they do not know. `scripts/inventory_local.py` adds these:

| Field | On | Content |
|---|---|---|
| `depth` | folders | Levels below the environment root. The root is `0`. |
| `direct_files` | folders | Files directly inside the folder, of any age. `null` for a noise folder or a folder that could not be read. |
| `version_of` | files | The base name the file is a version of, such as `informe.docx` for `informe_v2.docx`, `informe_final.docx`, `informe (2).docx` or `Copy of informe.docx`. `null` otherwise. |
| `migrated` | files | `true` for a file in a moved collection: copied in on the same day as many others, outside Downloads, and so counted as the person's own (see `signals-local.md`). `false` otherwise. |

A local file item, as written by the inventory:

```json
{
  "id": "Tesis/informe_v2.docx", "kind": "file", "name": "informe_v2.docx", "path": "Tesis", "ext": "docx",
  "created": "2026-09-02T10:14:00-05:00", "modified": "2026-10-20T18:40:00-05:00",
  "by_user": true, "action": "modified", "counterparts": [], "thread_id": null,
  "size_bytes": 48211, "noise": null, "version_of": "informe.docx"
}
```

### Noise reasons

| `noise` | Used for | Defined in |
|---|---|---|
| `automated` | Mail sent by a system. Also counted as a tool | `signals-email.md` |
| `bulk` | Promotions and mass mailings | `signals-email.md` |
| `never_opened` | Newsletters never read, files shared and never viewed | `signals-email.md`, `signals-cloud.md` |
| `large_list` | Mail to many recipients at once | `signals-email.md` |
| `spike` | A one-off burst of volume around a single event | `signals-email.md` |
| `system_folder` | System labels, system and development folders, hidden folders | `signals-email.md`, `signals-local.md` |
| `temp_file` | Caches, lock files and partial downloads | `signals-local.md` |
| `installer` | Installers and disk images | `signals-local.md` |
| `duplicate` | The same file again: same content, or same name and size in another folder | `signals-local.md`, `signals-cloud.md` |
| `cloud_synced` | A local folder synced with a cloud account | `signals-local.md`, `signals-cloud.md` |
| `hidden` | A hidden file that is not a known temporary file | `signals-local.md` |
| `sensitive_zone` | A folder or label holding sensitive or third-party data | `privacy.md` |

### Rules

- Record one item per action. When a file has several actions, such as created and starred, repeat its `id` with a different `action`. This keeps each signal's date. Local files are the exception: the file system keeps only one creation and one modification date, so the inventory writes one item per file with both.
- Mark noise instead of deleting it. Set `noise` to one of the [noise reasons](#noise-reasons). The scripts skip noise items but count them, so the summary can report what was left out and why.
- Write a noise folder or label as a single item, and write no items for what it contains. Listing its content adds volume and no signal.
- Include only fields read at the levels allowed in `privacy.md`. Never add message bodies, file content, GPS data or download source URLs.

### Fields by dimension

| Dimension | Fields the scripts read |
|---|---|
| production | `by_user` together with `action` = `sent`, `replied`, `created` or `modified` |
| attention | `action` = `replied`, `viewed` or `starred`, the same `id` repeated with `modified`, and own files whose `created` and `modified` fall in different months |
| grouping | `kind` = `folder` or `label`, and `path` (its depth, and whether files sit at the root or on Desktop and in Downloads) |
| relationships | `counterparts` and `thread_id` |
| time | `created` and `modified` |
| weight | `size_bytes` and `ext` |
