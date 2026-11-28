# Email signals

How to read an email environment (Gmail or Outlook): what to collect, what each signal is worth, what counts as noise, and how to collect at scale. Read this file only when the environment is email.

The item format is in `profile-dimensions.md`. Reading levels and categories you must never infer are in `privacy.md`. Thresholds that turn signals into profile lines are in `inference-rules.md`.

Every number marked `default` can be changed. Edit the key shown next to it in `scripts/defaults.json`.

## Contents

- [Collection](#collection)
- [Signals by dimension](#signals-by-dimension)
- [Automated senders](#automated-senders)
- [Noise](#noise)
- [Optional N3 signals](#optional-n3-signals)
- [Rationale](#rationale)

## Collection

### Window

- Sent mail: the last 180 days (`default`, `email.sent_window_days`). This is long enough to cover a full academic term or business quarter.
- Received mail: the same window, but only threads that contain a sent message. Read headers only (N1). Received mail is used to measure reciprocity and reply time, not to describe the person, because others wrote it.
- Spam and Trash: count them at N0 and collect nothing else, because they hold no choice of the person.

### Batches and API limits

- List message IDs page by page, then fetch metadata in batches of 100 (`default`, `email.batch_size`).
- Gmail: `users.messages.list` with `q=in:sent after:<date>`, then `users.messages.get` with `format=metadata` and `metadataHeaders` set to `From`, `To`, `Cc`, `Date`, `Subject`, `In-Reply-To`, `List-Unsubscribe`, `List-Id`, `Precedence` and `Auto-Submitted`. Discard the `snippet` field, because it is body text.
- Outlook: Microsoft Graph `/me/mailFolders/sentitems/messages` with `$select` limited to the same headers, plus `conversationId`, `flag`, `categories`, `hasAttachments` and `internetMessageHeaders`. Never select `body` or `bodyPreview`.
- When the API answers with a rate limit, wait and retry with growing pauses, then resume from the last page token. Never shorten the window silently. If you have to stop early, report the window you actually covered.

### Sampling

When the window holds more than 2,000 sent messages (`default`, `email.max_messages`), sample by month:

1. Count the sent messages per month at N0, and keep these counts for the summary.
2. Give each month a share of the limit in proportion to its volume, so busy and quiet months keep their shape.
3. Sample whole threads, not single messages, so reciprocity can still be measured.
4. Set `sampled: true`, and state the sampling in the completion summary.

### Mapping a message to an item

| Item field | Gmail | Outlook |
|---|---|---|
| `id` | `id` | `id` |
| `kind` | `message` | `message` |
| `name` | `Subject` of sent mail (N2). For received mail, reuse the thread's sent subject, or `""` if the person never wrote in that thread | Same rule, from `subject` |
| `path` | `labelIds` mapped to label names | Folder name plus `categories` |
| `ext` | Extension of the first attachment's file name, or `null` | Same, from attachment metadata |
| `created` | `internalDate` as ISO 8601 | `sentDateTime` or `receivedDateTime` |
| `modified` | `null` | `null` |
| `by_user` | `true` if the person is the sender, or for the person's own star | Same, or for the person's own flag |
| `action` | `replied` if the person sent it with `In-Reply-To` set, `sent` if the person sent it without, otherwise `received`. Add a separate `starred` item for a starred message | Same, with flagged mapped to `starred` |
| `counterparts` | `To` and `Cc` for sent mail, `From` for received mail, written as `privacy.md` allows | Same |
| `thread_id` | `threadId` | `conversationId` |
| `size_bytes` | `sizeEstimate` | Message size, if the connector returns it, otherwise `null` |
| `noise` | Reason from [Noise](#noise), or `null` | Same |

Write one `label` item for each label, using its name and parent labels. Mark system labels (`INBOX`, `SENT`, `CATEGORY_*`, `Sent Items` and similar) with `noise: "system_folder"`. They show how the client works, not how the person sorts mail.

## Signals by dimension

Weights are relative inside email: high signals carry a profile line on their own, medium ones support another signal, and low ones only add context. Outlook names are in brackets.

| Dimension | Signal | Level | What it reveals | Weight |
|---|---|---|---|---|
| relationships | Reciprocity: the person writes and the counterpart replies in the same thread | N1 | Real working relationships, as opposed to broadcasts | high |
| relationships | Share of threads the person starts | N1 | Coordinating role (starts many threads) or responding role (starts few) | medium |
| relationships | Who the person puts in Cc | N1 | Supervisors and stakeholders kept informed, and so the hierarchy | medium |
| relationships | Internal versus external share, by domain | N1 | A role facing inward (staff, students) or outward (clients, partners, freelance work) | medium |
| production | Words repeated across sent subjects | N2 | Projects, courses and clients | high |
| production | Sent volume per month | N0 | Workload and active periods | low |
| attention | Threads the person replies to | N1 | Which conversations matter | high |
| attention | Reply time per contact | N1 | Priority people | medium |
| attention | Starred [flagged] | N0 | Items the person marked on purpose | medium |
| attention | Important [Focused] | N0 | The client's own guess of priority, not the person's choice | low |
| grouping | Own labels [folders, categories] and how many messages each holds | N0 | The categories the person thinks in | high |
| grouping | Inbox size: near zero or piling up | N0 | Organizing style: filer or piler | medium |
| time | Hours and days of sending | N1 | Working hours and weekly rhythm | medium |
| time | Recurring weekly or monthly sends, such as "monthly report" or "acta" | N2 | Recurring obligations and their calendar | high |
| weight | Attachments kept, by type and size | N0 | The document types of the person's trade | low |

## Automated senders

Automated mail says nothing about who the person is. It does say which tools they use and which obligations they have. Treat it as follows:

- Mark it `noise: "automated"`, so that it does not count toward identity, relationships or attention.
- Still count it by sending domain. `scripts/aggregate_signals.py` turns these counts into tool hints.

Detect automated mail with any of these:

- A local part such as `no-reply`, `noreply`, `donotreply`, `notifications` or `mailer-daemon`.
- A `List-Unsubscribe` or `List-Id` header, `Precedence: bulk` or `list`, or `Auto-Submitted` set to any value other than `no`.
- The same sender writing to many recipients with nearly identical subjects.

| Tool | Hint |
|---|---|
| Moodle, Google Classroom, Canvas | Courses, as a student or a teacher |
| Jira, GitHub, GitLab | Software or technical work |
| A CRM (Salesforce, HubSpot) or an ERP (SAP, Odoo) | Area: sales, operations or finance |
| Zoom, Teams, calendar invitations | Meeting load and the meeting calendar |

A tool hint is a hypothesis. It enters the profile only through the rules in `inference-rules.md`. Some automated mail reveals sensitive categories, such as health apps. `privacy.md` decides what to do with those.

## Noise

Mark noise with its reason in `noise`. Do not delete it. The counts by reason go into the summary.

| Noise | How to detect it | `noise` |
|---|---|---|
| Promotions | `CATEGORY_PROMOTIONS`, or `List-Unsubscribe` from a commercial domain | `bulk` |
| Newsletters never opened | Still `UNREAD` [`isRead: false`] past the window's midpoint | `never_opened` |
| Institutional mass mailings | Sent to an all-staff or all-students list, or with `Precedence: bulk` | `bulk` |
| Copies to large lists | More than 20 recipients in To and Cc together (`default`, `email.large_list_recipients`) | `large_list` |
| One-off spikes | A subject that appears in only one week, when that week holds more than 3 times the median weekly volume (`default`, `email.spike_factor`) | `spike` |
| Automated senders | See [Automated senders](#automated-senders) | `automated` |
| System labels | See [Mapping a message to an item](#mapping-a-message-to-an-item) | `system_folder` |

A spike is real activity. It is still noise, because a single event, such as a conference or an incident, would otherwise look like a lasting project.

## Optional N3 signals

Use these only to resolve a specific doubt that N0 to N2 left open. Record each read as `privacy.md` requires. None of them needs N4.

- Signature of a recent sent message: job title and unit. This resolves the role when domains and subjects are not enough.
- Speech acts in the first lines of a few sent messages. Asking and approving suggest a higher position. Delivering and confirming suggest a lower one. Read as few messages as the doubt needs, all in service of that one doubt.

## Rationale

- Interaction history predicts behavior better than content. Historical interaction features are among the strongest predictors of whether and when a person replies ([Yang et al., SIGIR 2017](https://doi.org/10.1145/3077136.3080782)). This is why N1 relationship signals weigh more than subjects.
- Personalization reduces errors. Gmail's Priority Inbox combines a global model with a per-user model learned from each person's own actions ([Aberdeen et al., 2010](https://research.google/pubs/the-learning-behind-gmail-priority-inbox/)). This is why each environment keeps its own profile, built from the person's actions.
- Most mail is automated. About 90% of non-spam mail in a large webmail dataset was machine-generated ([Grbovic et al., CIKM 2014](https://doi.org/10.1145/2661829.2662018)). This is why automated mail is marked before any inference.
