# Local signals

How to read a local folder in the file explorer. It has the fewest social signals, but it shows the person's trade and organizing style better than any other environment. Read this file only when the environment is local.

The item format is in `profile-dimensions.md`. Reading levels, forbidden metadata and sensitive zones are in `privacy.md`. Thresholds are in `inference-rules.md`.

Every number marked `default` can be changed. Edit the key shown next to it in `scripts/defaults.json`.

## Contents

- [Collection](#collection)
- [Signals by dimension](#signals-by-dimension)
- [Location as state](#location-as-state)
- [Own versus acquired](#own-versus-acquired)
- [File names](#file-names)
- [Noise](#noise)
- [Organizing style](#organizing-style)
- [Sources](#sources)

## Collection

- Run `scripts/inventory_local.py` on the profiled folder. It walks the full tree, reads file system metadata only and writes `signals-<environment>.json`. Running applications is not needed, and opening files with one could change their dates.
- Own files window: files modified in the last 12 months (`default`, `local.files_window_months`). Older files still count for structure and weight at N0, but they produce no items.
- Volume limit: above 50,000 file items (`default`, `local.max_items`), the inventory samples by first-level folder and sets `sampled: true`. The folder tree is always complete.
- File names of own files are N2. The window and the volume limit are the bound on that N2 sample that `privacy.md` requires. Files in Downloads sit in the person's own folder, so their names are N2 as well.
- The full folder tree is read regardless of dates. Organizing style lives in the structure, not only in recent files.
- Do not follow shortcuts, symbolic links or junctions. They point outside the profiled folder or loop back into it.
- Do not read online-only cloud placeholders (OneDrive Files On-Demand, Dropbox online-only files). Reading one triggers a download. Reading its metadata does not.
- Skip the `profiles/` folder at the root, because the skill must not profile its own output.

## Signals by dimension

Weights are relative inside local: high signals carry a profile line on their own, medium ones support another signal, and low ones only add context.

| Dimension | Signal | Level | What it reveals | Weight |
|---|---|---|---|---|
| grouping | Names of first- and second-level folders | N0 | The person's own taxonomy: projects, courses, clients, roles | high |
| grouping | Tree depth | N0 | Organizing style: filer (deep) or piler (shallow) | medium |
| grouping | Loose files at the root, on Desktop and in Downloads | N0 | Organizing style, and pending or reminder items | medium |
| production | Extension, and so the application, of own files | N0 | Trade: `.ipynb` and `.py` for data analysis, `.dwg` for technical design, `.tex` for academic writing, `.psd` for graphic design | high |
| production | Successive versions: `_v2`, `final`, `final_final` | N2 | Work the person drafted and revised, not received | high |
| attention | Files changed in several different months | N0 | What the person keeps coming back to | medium |
| time | Modification date | N0 | Activity per month and per project. Reliable | high |
| time | Creation date | N0 | When a file appeared in this folder. Copying a file resets it, and Linux often does not keep it. A creation date later than the modification date means a copied or downloaded file | low |
| time | Last access date | N0 | Unreliable. Windows and Linux often disable or delay its updates, so do not use it for inference | low |
| weight | Size per folder and per file type | N0 | What the person keeps even though it takes up space: media, datasets, archives | low |
| relationships | Author in Office or PDF document properties, reduced to "the person's own name: yes, no or unknown" | N2 | Whether the person made the file or received it. Do not store third-party author names | low |

The file system keeps only the last modification date of each file. Approximate repeated work from two dates: the creation month and the modification month. Also use version series whose members carry dates in different months. Both are a lower bound on how often the person came back.

Read document properties from the file's metadata block only. That is `docProps/core.xml` in Office files and the info dictionary in PDFs, never the body. This counts as N2 and does not need an application.

## Location as state

Where a file sits says what state it is in, not only what it is about ([Barreau and Nardi, 1995](https://doi.org/10.1145/221296.221307)). Interpret location before judging order.

| Location | State | How to read it |
|---|---|---|
| Desktop | Ephemeral or reminder | Work in progress, or something placed in sight on purpose. A file on the desktop is not always disorder |
| Downloads | Ephemeral, acquired | Arrived from outside. It becomes the person's own only when it is moved or edited |
| Structured folders named after projects, courses or clients | Working | Active work. The main source of projects and courses |
| Folders named after years, or "Archive", "Archivo", "Old", "Viejo" | Archived | Closed work. A source for history and for `closed` lines, not for `active` ones |

## Own versus acquired

- Acquired: any file inside Downloads. Set `by_user: false`, with `action: "received"` while it is untouched and `action: "modified"` once it was edited there. Editing a file in Downloads shows attention, not ownership.
- Adopted: a file that came from outside and was later moved out of Downloads into a structured folder. Treat it as the person's own, because moving it into their own structure is a choice.
- Copied in: a creation date later than the modification date. Likely received or copied from another device. It counts as own only if it was later modified.
- Moved collection: at least 20 copied-in files (`default`, `local.migration_min_files`) that share a creation day, outside Downloads. A new computer or a restored backup copies everything at once, so these files are the person's own. The inventory sets `by_user: true` and `migrated: true` on them. The exception is an unpacked archive: when the files sit under a folder named like a `.zip`, `.rar`, `.7z` or `.tar` file found anywhere in the tree, such as `Curso_Python/` next to `Downloads/Curso_Python.zip`, they stay received.
- The internet origin mark (the Windows `Zone.Identifier` stream, the macOS quarantine attribute) may be used only as a yes-or-no flag. Check whether it exists. Never read its value. `privacy.md` explains why.

## File names

File names of own files are read at N2.

- Repeated tokens: course codes, client names, project names. A token that appears in many names, across folders and months, is a candidate project or course.
- Dates in the name: whether the person writes dates, and in what format (`2026-03-14`, `20260314`, `14-03-2026`). A consistent date prefix indicates a filer.
- Convention: separators (`snake_case`, `kebab-case`, spaces, `CamelCase`), numeric prefixes (`01_`, `02_`), and how stable they are across folders.
- Automatic names, such as `IMG_1234`, `DSC_0042`, `Scan_001`, `Screenshot`, `Captura de pantalla`, `documento (3)`, `Untitled` or `Sin título`. They say something about style: the person leaves names as they come. They say nothing about topics, so do not take tokens from them.

## Noise

Mark noise in `noise`. Do not delete it. For a noise folder, write a single `folder` item with the reason, and no items for what it contains. Listing its content adds volume and no signal.

| Noise | Examples | `noise` |
|---|---|---|
| Windows system folders | `AppData`, `$Recycle.Bin`, `System Volume Information`. `Windows`, `Program Files` and `ProgramData` only at the top of a drive, so a user folder named "Windows" stays signal | `system_folder` |
| macOS system folders | `Library`, `.Trash`, `.Spotlight-V100`, `.fseventsd`, app bundles (`*.app`), photo library packages (count their size only) | `system_folder` |
| Linux system folders | `.cache`, `.config`, `.local`, `.local/share/Trash`, `snap`, other hidden folders in the home directory | `system_folder` |
| Development artifacts | `node_modules`, `.git`, `.venv`, `venv`, `__pycache__`, `.idea`, `.vscode`. `build`, `dist` and `target` only next to a project marker such as `package.json`, `pyproject.toml`, `pom.xml` or `.git`, so an architect's `build` folder stays signal | `system_folder` |
| Caches and temporary files | `Thumbs.db`, `desktop.ini`, `.DS_Store`, `._*`, `~$*`, `*.tmp`, `*.part`, `*.crdownload` | `temp_file` |
| Installers | `*.exe`, `*.msi`, `*.dmg`, `*.pkg`, `*.deb`, `*.iso` in Downloads | `installer` |
| Duplicates | Same name and size in another folder. The most recently modified copy stays signal | `duplicate` |
| Hidden files | Hidden files that are not a known temporary file, such as `.gitignore` | `hidden` |
| Cloud-synced folders | `OneDrive`, `Dropbox`, `Google Drive` or `My Drive`, `iCloud Drive`, or a folder holding sync markers such as `.dropbox` | `cloud_synced` |

- A `.git` folder is noise, but its presence is a signal. The parent folder is a code repository, and that counts toward production and trade.
- Detect duplicates by name and size only. Comparing content would mean reading files.
- Suffixes such as `_v2`, `final`, `(1)`, `- copia` or `Copy of` mark a version, not a duplicate. The inventory writes the base name in `version_of`, because a series of versions is evidence of own work (see production above).
- Cloud-synced folders would be counted twice, once here and once in the cloud environment. Mark them `cloud_synced`, tell the person, and suggest profiling that account as a `cloud-<provider>-<account>` environment.

## Organizing style

Read style from the structure. The definitions of filer, piler and searcher are in `recognition-targets.md`. The thresholds are in `inference-rules.md`.

| Indicator | Filer | Piler | Searcher |
|---|---|---|---|
| Tree depth | Deep, many levels | Shallow | Shallow or flat |
| Loose files at the root, on Desktop and in Downloads | Few | Many, kept as visible reminders | Many, but not used as reminders |
| Use of folders | Many folders, used consistently, often with dates or numeric prefixes | Few folders, piles grouped by date or type | Few large folders with descriptive file names, relying on search |

- Style can differ by area. A person can file their thesis carefully and pile everything else. Describe each area when it differs.
- Read style in this environment only. The same person often organizes each tool differently ([Boardman and Sasse, CHI 2004](https://doi.org/10.1145/985692.985766)). This is one more reason to keep each environment's profile separate.

## Sources

- Barreau, D. and Nardi, B. (1995). Finding and reminding: file organization from the desktop. *SIGCHI Bulletin* 27(3). [doi:10.1145/221296.221307](https://doi.org/10.1145/221296.221307)
- Boardman, R. and Sasse, M. A. (2004). "Stuff goes into the computer and doesn't come out": a cross-tool study of personal information management. *CHI 2004*. [doi:10.1145/985692.985766](https://doi.org/10.1145/985692.985766)
