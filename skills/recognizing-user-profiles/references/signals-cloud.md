# Cloud signals

How to read a cloud storage environment: Google Drive, OneDrive or Dropbox. Cloud storage has metadata that the file explorer lacks: who owns a file, who edits it and what the person viewed. Read this file only when the environment is cloud.

The item format is in `profile-dimensions.md`. Reading levels and forbidden metadata are in `privacy.md`. Thresholds are in `inference-rules.md`.

Every number marked `default` can be changed. Edit the key shown next to it in `scripts/defaults.json`.

## Contents

- [Collection](#collection)
- [Field equivalents by provider](#field-equivalents-by-provider)
- [Signal combinations](#signal-combinations)
- [Duplicates](#duplicates)
- [Sync with a local folder](#sync-with-a-local-folder)
- [Missing fields](#missing-fields)
- [Sources](#sources)

## Collection

### What to list

- Own files: files the person owns or modified in the last 12 months (`default`, `cloud.files_window_months`).
- Attention: files the person viewed or starred in the same window, whoever owns them.
- Shared with the person: files shared in the same window. They are needed to find `never_opened` noise and outside material the person looks at.
- Folder tree: every folder, whatever its dates, because organizing style lives in the structure.
- Trash: count it at N0 and list nothing, because discarded files are not a current choice.

### How to list

- Page through the results and request only the fields in [Field equivalents](#field-equivalents-by-provider). Every extra field costs quota and may carry data the profile must not hold.
- Never request location fields: `imageMediaMetadata` in Drive, `location` and `photo` in OneDrive, `media_info` in Dropbox. `privacy.md` explains why.
- Google Drive: `files.list` with a `fields` mask and `q` filters such as `'me' in owners`, `modifiedTime > '<date>'`, `viewedByMeTime > '<date>'`, `sharedWithMe = true` and `trashed = false`. Add `includeItemsFromAllDrives=true` and `supportsAllDrives=true` to cover shared drives.
- OneDrive: list `/me/drive/root/children` recursively, or use delta queries, with `$select` limited to the needed properties.
- Dropbox: `files/list_folder` with `recursive=true`, then `files/list_folder/continue` until `has_more` is false. Use `sharing/list_received_files` for files shared with the person.
- When the API answers with a rate limit, wait, retry with growing pauses, and resume from the last page token or cursor. If you stop early, report the window you actually covered.

### Sampling

When own files in the window exceed 5,000 (`default`, `cloud.max_files`), sample by month. Give each month a share in proportion to its volume, keep the full folder tree, set `sampled: true`, and state it in the summary.

### Mapping a file to an item

Write one item per action, as `profile-dimensions.md` describes. Drive names are shown here. The equivalents for the other providers are in the next table.

| Item field | Value |
|---|---|
| `id` | `id` |
| `kind` | `folder` for the folder MIME type, otherwise `file` |
| `name` | `name`. Own files are N2. Names of files shared with the person count as N3 under `privacy.md`, so leave them `""` unless the person viewed the file |
| `path` | Parent folder path, resolved from `parents` through the folder tree |
| `ext` | File extension. For Google native files, use `gdoc`, `gsheet`, `gslides` or `gform`, so the file type still counts as a trade signal |
| `created` | `createdTime` |
| `modified` | `modifiedByMeTime` for `modified`, `viewedByMeTime` for `viewed`, `sharedWithMeTime` for `shared_with_me` |
| `by_user` | `true` if `ownedByMe` or `modifiedByMe` is true |
| `action` | `created`, `modified`, `viewed`, `starred` or `shared_with_me` |
| `counterparts` | `owners`, `sharingUser` and `lastModifyingUser` when they are not the person, written as `privacy.md` allows |
| `thread_id` | `null` |
| `size_bytes` | `quotaBytesUsed` as an integer |
| `noise` | Reason, or `null` |

## Field equivalents by provider

"No equivalent" means the provider's official reference has no such field. The suggested replacement is an approximation. Name it in the summary when you use it.

| Google Drive (`files`, API v3) | OneDrive (Microsoft Graph `driveItem`) | Dropbox (API v2) |
|---|---|---|
| `ownedByMe` | No equivalent. Approximate it: the item is in `/me/drive` (not a `remoteItem`) and `shared.owner` is the person | No equivalent. Files from `list_folder` without `sharing_info` live in the person's own space |
| `owners` | `shared.owner` | `owner_display_names`, `owner_team` (in `SharedFileMetadata`, from `list_received_files`) |
| `modifiedByMe` | No equivalent. Approximate it: `lastModifiedBy` is the person | No equivalent. Approximate it: `sharing_info.modified_by` is the person's account |
| `modifiedByMeTime` | No equivalent. Use `lastModifiedDateTime` when `lastModifiedBy` is the person | No equivalent. Use `server_modified` when `modified_by` is the person, or when the file is not in a shared folder |
| `lastModifyingUser` | `lastModifiedBy` | `sharing_info.modified_by` (only in shared folders) |
| `viewedByMe` | No equivalent. The `analytics` relationship holds view activity per item | No equivalent. `time_last_seen` exists only per member, through `list_file_members` |
| `viewedByMeTime` | No equivalent. `fileSystemInfo.lastAccessedDateTime` appears in responses of `/me/drive/recent`, which is deprecated | No equivalent |
| `sharedWithMeTime` | `shared.sharedDateTime` | `time_invited` |
| `sharingUser` | `shared.sharedBy` | No equivalent |
| `shared` | Presence of the `shared` facet | Presence of `sharing_info`, or `has_explicit_shared_members` |
| `starred` | No equivalent | No equivalent |
| `createdTime` | `createdDateTime` | No equivalent. `client_modified` is the last modification time on the client, not the creation time |
| `modifiedTime` | `lastModifiedDateTime` | `server_modified` |
| `mimeType` | `file.mimeType` | No equivalent. Use the extension in `name` |
| `parents` | `parentReference` (`id`, `path`) | `path_lower`, `path_display` |
| `quotaBytesUsed` | `size` | `size` |
| `md5Checksum` | No equivalent. `file.hashes` holds `quickXorHash`, `sha1Hash` and `crc32Hash` | No equivalent. `content_hash` is a Dropbox-specific SHA-256 block hash |
| `trashed` | Presence of the `deleted` facet | `DeletedMetadata`, returned when `include_deleted=true` |
| `driveId` (shared drive) | `parentReference.driveId` with `driveType` `documentLibrary` | `owner_team`, or a team folder in the path |

Two Microsoft Graph endpoints are deprecated: `/me/drive/recent` and `/me/drive/sharedWithMe`. Microsoft says they run degraded until November 2026 and then stop returning data. Do not depend on them. If they return nothing, treat OneDrive attention and shared-with-me signals as missing fields.

## Signal combinations

Weights are relative inside cloud. High signals carry a profile line on their own, medium ones support another signal, and low ones only add context.

| Combination | Meaning | Weight |
|---|---|---|
| `ownedByMe` + recent `modifiedByMe` | Active own production | high |
| Shared with the person and never viewed (`viewedByMe` false) | Noise. Mark `noise: "never_opened"` | none |
| Viewed often without being the owner | Attention to other people's material. If it comes from another area, a possible interest | medium |
| `starred` | Importance the person declared | medium |
| Shared by the person and edited by others: `ownedByMe` + `shared`, and `lastModifyingUser` is someone else or `modifiedTime` is later than `modifiedByMeTime` | Real collaboration. This is the cloud equivalent of email reciprocity | high |
| In a shared drive (`driveId` present) | Membership in a team. The owner is the organization | medium |

Drive does not populate `ownedByMe`, `owners` or `shared` for shared drive items. In shared drives, use `modifiedByMe` to decide whether a file is the person's production.

## Duplicates

- Binary files: the same `md5Checksum` in Drive, `file.hashes.quickXorHash` in OneDrive or `content_hash` in Dropbox means the same content.
- Google native files have no `md5Checksum`, because Drive computes it only for files with binary content. Compare them by name, `size` and `modifiedTime` together.
- Drive shortcuts (`application/vnd.google-apps.shortcut`) point to another file. Treat them as duplicates of their target.
- Keep the copy with the most recent own activity. Mark the others `noise: "duplicate"`, so the same work does not count twice.

## Sync with a local folder

When a local folder syncs with this account, the same file exists in both places. Each profile is independent, but one file must not look like two pieces of work.

- The local inventory marks sync folders as `cloud_synced` (see `signals-local.md`). Those files belong to this cloud environment.
- Backups of local folders also live in the cloud: the Drive "Computers" section, OneDrive backup of Desktop, Documents and Pictures, and Dropbox Backup. Read them as cloud files, and say in the summary that they mirror a local folder.
- To recognize a file present in both places, match its relative path, name, size and modification date. Do not hash local files, because hashing means reading their content.

## Missing fields

A connector may return fewer fields than the API defines.

1. Check the first page of results and list which requested fields are missing or always empty.
2. For each missing field, use the replacement from the equivalents table, or drop the signals that depend on it.
3. Continue with what is available, and lower the confidence of the affected dimension instead of guessing.
4. Name every missing field and every replacement in the completion summary. For example: "`viewedByMeTime` missing, so attention is based on stars only."

## Sources

- [Google Drive API v3, `files` resource](https://developers.google.com/drive/api/reference/rest/v3/files)
- [Microsoft Graph `driveItem`](https://learn.microsoft.com/en-us/graph/api/resources/driveitem), [`shared`](https://learn.microsoft.com/en-us/graph/api/resources/shared), [`hashes`](https://learn.microsoft.com/en-us/graph/api/resources/hashes), [`itemReference`](https://learn.microsoft.com/en-us/graph/api/resources/itemreference), [`drive: recent`](https://learn.microsoft.com/en-us/graph/api/drive-recent), [`drive: sharedWithMe`](https://learn.microsoft.com/en-us/graph/api/drive-sharedwithme)
- Dropbox API v2 specification: [`files.stone`](https://github.com/dropbox/dropbox-api-spec/blob/master/files.stone), [`sharing_files.stone`](https://github.com/dropbox/dropbox-api-spec/blob/master/sharing_files.stone), [content hash](https://docs.dropboxapi.com/dropbox-api/docs/technical-reference/content-hash)
