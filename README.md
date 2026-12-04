# Apple Notes → Pages

Merges **all** your Apple Notes into **one** Pages document — with a clickable
table of contents, preserved formatting and embedded images. One command,
repeatable, strictly read-only.

![macOS](https://img.shields.io/badge/tested%20on-macOS%2026-lightgrey)
![License](https://img.shields.io/badge/License-MIT-blue)
![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)

```bash
./export-notes
```

> Runs with no installation: only macOS built-ins (AppleScript/JXA, `sips`) and
> the Python standard library. No `pip install`, no network access, no
> third-party services.

*[Deutsche Fassung](README.de.md)*

---

## Installation

```bash
git clone https://github.com/DanielEnki420/apple-notes-to-pages.git
cd apple-notes-to-pages
./export-notes --test
```

No build step, nothing to install. If you downloaded a ZIP instead of cloning,
make the script executable once: `chmod +x export-notes`.

**Requirements**

| | |
|---|---|
| macOS | with Apple Notes (always present) |
| Pages | free from the Mac App Store — without it you get a DOCX |
| Python 3 | the system one is enough (`/usr/bin/python3`) |

macOS ships Python 3 with the Command Line Tools. If it is missing, the first
run offers to install them, or you can trigger it with
`xcode-select --install`.

Pillow (PIL) is **optional**. When present it is used for image scaling;
otherwise the script falls back to `sips`, a macOS built-in, which handles
sizing, scaling and format conversion just as well. Both paths are tested.

**macOS permissions.** On the first run macOS asks once for permission to
control Notes and Pages (System Settings → Privacy & Security → **Automation**,
for the app you run the script from, e.g. Terminal). Confirm both prompts —
without them the script cannot read your notes, and it stops with a clear
message and exit code 1. The script never tries to bypass these protections.
iCloud Drive must be enabled, because the result is stored in
`iCloud Drive/Apple Notes Export/`.

## Tested with

**Real end-to-end** (Apple Notes → Pages, real data): developed and verified by
the author on **macOS 26.6 with Pages 15.3** against a single iCloud account
holding ~270 notes. That is the only combination verified with real
applications. It should work on older macOS versions — the interfaces it uses
(Notes and Pages scripting, `sips`) have been around for years — but that is
untested, as are other account types (Gmail, Exchange, "On My Mac"), shared
notes and much larger collections.

**Automated tests** (synthetic notes, *mocked* Notes/Pages) cover the script's
logic, error handling, safety checks and report. They were run on macOS 27.2.1
with Python 3.15.2 and Node 22. They do not prove that a real export works on a
given macOS/Pages version — see [docs/TESTING.md](docs/TESTING.md) for what the
tests do and do not show, and for the manual end-to-end checklist.

If you run into trouble on a different setup, an issue with your macOS and
Pages version is genuinely useful.

## Usage

```bash
./export-notes              # full export
./export-notes --test       # 3 notes only, to try it out
./export-notes --docx       # produce DOCX only, skip the Pages step
./export-notes --status     # what changed since the last export?
./export-notes --cleanup # delete the intermediate files (see Privacy)
```

**Result:** `iCloud Drive/Apple Notes Export/Apple Notes Gesamtexport.pages`

`--status` takes a fresh look at Apple Notes and compares it with the last
export. It reads titles and dates only, no content, so it finishes in about a
second.

### Note order

```bash
./export-notes --order diary     # oldest first (default, "diary")
./export-notes --order reverse  # newest first
./export-notes --order modified    # most recently edited first
./export-notes --order folder       # grouped by folder, as in Notes
./export-notes --order title        # alphabetical
```

`diary` sorts by **creation date**, not by last modification — otherwise an
old note would jump to the front the moment you touch it. The three
chronological orders group the table of contents by year; `folder` groups it by
folder name.

### Output formats

```bash
./export-notes --formats pages,pdf        # additionally a PDF
./export-notes --formats pages,pdf,epub   # PDF and e-book
# available: pages, pdf, epub, word, text
```

Image quality in PDF and EPUB is adjustable. For roughly 270 notes the
resulting PDF is about 4.5 MB at `good`, 7 MB at `better` and 71 MB at `best` —
which is why `good` is the default.

```bash
./export-notes --formats pages,pdf --quality better
```

### Scheduled export

```bash
./export-notes --schedule daily              # every day at 20:00
./export-notes --schedule weekly          # Sundays at 20:00
./export-notes --schedule daily --at 03:30   # your own time
./export-notes --schedule status                # show what is set up
./export-notes --schedule off                   # turn it off
```

Other options carry over, e.g. `--schedule daily --formats pages,pdf`.
Scheduling uses launchd, the macOS mechanism for recurring jobs.

Two things to know: Pages briefly opens on screen during an automated run —
unavoidable, as Pages only exports in the foreground. And on the first run macOS
asks once for permission to control Notes and Pages; that prompt has to be
confirmed or the scheduled export aborts.

### Language

Messages follow your system language (German or English). Override it with
`--lang de|en` or the environment variable `EXPORT_NOTES_LANG`. The German
option names (`--reihenfolge`, `--formate`, `--zeitplan`, `--bildqualitaet`,
`--aufraeumen`, `--um`) remain valid aliases.

## What the document contains

- A title page, then a clickable table of contents grouped by year (or folder)
- Per note: the title as **Heading 1**, then folder and date, then the content
- Every note starts on a new page
- Preserved: bold, italic, underline, strikethrough, bullet and numbered lists,
  tables, links, images and monospaced text (terminal output and code stay
  recognisable as such)

Pages can additionally show its own automatically maintained table of contents
via **View → Show Table of Contents**, because every note title is a real
Heading 1 paragraph.

## Exit codes and the export report

The script never reports success unless everything it was asked to do is done.

| Exit code | Status in the report | Meaning |
|---|---|---|
| `0` | `success` | Every note that can be exported is in the document completely and every requested output exists. Password-protected notes and excluded folders are **not** in the document: they are counted as *skipped* — check `skipped` in the report, `success` does not mean `skipped` is 0 |
| `3` | `partial_failure` | The document exists, but notes are missing or incomplete (lost image, unreadable text, unreadable note) or a requested output (e.g. the PDF, or Pages itself) is missing |
| `1` | `failure` | No usable result: no access to Notes, target not writable, build failed, interrupted, no note in the document at all (e.g. everything was skipped: `nothing_exported`), … |
| `2` | – | Wrong usage (unknown option, invalid value) |

Every run writes a machine-readable report to
`logs/export_<timestamp>.report.json` (schema:
[docs/export-report.schema.json](docs/export-report.schema.json)):

```json
{
  "schema_version": "1.0",
  "status": "partial_failure",
  "mode": "all",
  "notes_detected": 25,
  "exported_complete": 22,
  "exported_partial": 1,
  "skipped": 1,
  "failed": 1,
  "images_included": 40,
  "duration_ms": 12500,
  "outputs": [{"format": "pages", "status": "ok", "file": "Apple Notes Export.pages"}],
  "warnings": [{"code": "locked", "count": 1}],
  "errors": [{"code": "read_error", "count": 1}],
  "incomplete_notes": [{"index": 7, "status": "partial", "reasons": ["image_lost"]}],
  "generated_at": "2026-12-04T18:00:00Z"
}
```

`exported_complete + exported_partial + skipped + failed` always equals
`notes_detected`. The report holds only counters, codes and note indices — no
titles, no note text, no paths. The console summary does show titles of
problem notes so you can find them; the log file does not.

## Privacy and safety

- Apple Notes is accessed **read-only**. No note is ever modified, moved or
  deleted.
- Existing files are **never overwritten**. The result is moved into place with
  an atomic "fail if it exists" rename; if `Apple Notes Export.pages` exists
  you get `Apple Notes Export (2).pages` and so on. This also covers the
  temporary files in Pages' own folder: they use a unique per-run name, and only
  exactly those names are cleaned up.
- No network access, no third-party services, nothing gets installed. Note
  images are only taken from the note itself (`data:` content); external image
  URLs and `file:` paths are never fetched or read.
- Note text is never placed into AppleScript/JXA source or shell commands:
  paths and option values are passed as arguments and validated.
- The "Recently Deleted" folder is deliberately skipped. Notes' scripting
  interface has no trash property or folder type, so the folder can only be
  recognised **by name**. `lib/trash_names.py` reads the localized names from
  Notes' own localization table: English, German (`Zuletzt gelöscht`) and
  Italian (`Eliminate`) always, plus your system languages. Matching the name
  to the real folder is derived from that table and **not verified on a real
  Notes account**; a folder with another name is exported, and a regular folder
  that happens to carry one of these names is skipped and counted — check
  `skipped` in the report.
- **While exporting, your note contents sit in `work/` as plain text** (readable
  by your user only: directories `0700`, files `0600`). That directory is in
  `.gitignore` and must never be committed anywhere. Keep the project folder
  outside synced folders if you do not want those copies synced. Run
  `./export-notes --cleanup` afterwards to remove it; the finished document and
  the content-free JSON reports are kept.
- Logs contain counts, note indices and folder names — never titles or text.
- Only one export runs at a time; a second start is refused, and `--cleanup`
  refuses while an export is running.

See [SECURITY.md](SECURITY.md) for the threat model and how to report a
vulnerability.

## What is exported — and what is not

| Content | Status |
|---|---|
| Plain and formatted text (bold, italic, underline, strikethrough, monospace) | exported |
| Headings, bullet/numbered lists, links (`http`, `https`, `mailto`, `tel`) | exported |
| Tables | exported (nesting depth and complex layouts untested) |
| Images (PNG, JPEG, GIF, HEIC → JPEG) | exported; large ones scaled to 1400 px |
| Empty notes | exported; marked "no displayable content" |
| Notes with identical titles | all exported; the table of contents adds the date |
| Password-protected notes | **not exported** — Apple does not hand their content to automation. Title plus a visible notice; counted as *skipped* (`locked`) |
| Image that cannot be read / external image | **not included**, visible placeholder in the document, note counted as *partial* |
| Other attachments (PDF, scans, audio, drawings) | **not included**; placeholder in the document, note counted as *partial*. Detection compares the attachment count Notes reports with what arrives in the text; this heuristic is unverified on real data |
| Nested folders | read via the account's folder list; whether Notes returns nested folders there is **unverified** |
| Notes in "Recently Deleted" | skipped on purpose (counted); recognised by localized folder name, unverified on real data |
| Pages-specific fidelity (fonts, spacing, table layout) | determined by Pages' DOCX import; only visible in real Pages — spot-check a few notes |

## Known limits

**Password-protected notes.** Apple does not hand the contents of locked notes
to automation — with any tool, not just this one. Such notes appear in the
document with their title and a visible note, and the report counts them as
*skipped*. Unlock them in Apple Notes and export again if you need their
content.

**Large images** are scaled down to 1400 px on the longest edge so the document
stays responsive in Pages. Adjustable via `MAX_PIXELS` in `lib/build_docx.py`.
Scaling uses Pillow when available and `sips` otherwise.

**HEIC photos** (from iPhone) are converted to JPEG using the macOS built-in
`sips`, because DOCX does not know that format.

**Pages conversion is not verifiable from outside.** The script checks that the
DOCX is well-formed and that Pages produced a file that stopped growing — not
what Pages did with each paragraph. Spot-check the result (see below).

**Scheduled runs** open Pages briefly on screen and need the Automation
permission granted once, interactively.

## Troubleshooting

| Symptom | What to do |
|---|---|
| `✗ No access to Apple Notes` (exit 1) | System Settings → Privacy & Security → Automation: allow your terminal to control Notes (and Pages). Then run again. |
| `The target folder is not writable` (exit 1) | iCloud Drive signed out/disabled, or the folder has restrictive permissions. Fix that and run again; nothing was written. |
| `Pages did not respond in time` (exit 3) | A dialog in Pages is probably waiting for input (after 30 minutes the step is aborted). Dismiss it and run again. The DOCX is stored as fallback. |
| Exit 3, report lists `image_lost` / `attachment_unsupported` | Those items are not in the document (placeholders mark where). Open the note in Apple Notes for the original. |
| `An export is already running` | Wait, or if the process is gone, the stale lock is replaced automatically on the next start. |
| Leftover `export-notes-stage-…` files in the Pages folder | Only appear after a hard crash (power loss, `kill -9`). They belong to a past run and can be deleted by hand. |

**Repeating a failed export safely.** Just run `./export-notes` again. Nothing is
overwritten: the new result is stored next to the earlier one as
`Apple Notes Export (2).pages`. Delete the incomplete earlier file yourself when
you no longer need it. `--status` shows what changed in Notes since the last
non-failed full export.

## Tests

```bash
python3 -m unittest discover -s tests -t . -v   # mock-based unit + integration tests
python3 tests/mutation_check.py                 # do the tests notice deliberately broken code?
python3 tests/secret_scan.py --history          # secret scan
```

The tests use synthetic notes and a fake `osascript`; they never touch your
Apple Notes. Details, test levels and the manual end-to-end checklist:
[docs/TESTING.md](docs/TESTING.md).

## Verifying the result yourself

Two pitfalls that easily cause false alarm:

**Pages' plain-text export omits table contents.** Checking an exported document
for completeness via "Export → Plain Text" will appear to lose everything inside
tables. Export as PDF instead for a meaningful check.

**PDF text cannot be extracted naively.** Umlauts and the fl/fi/ff ligatures come
out mangled with simple extraction, and kerning splits words into fragments. A
plain string comparison then reports gaps that are not there.

## How it works

```
export-notes           main script, drives the process
lib/extract.js         reads the notes (JXA, read-only) → HTML + manifest.json
lib/build_docx.py      builds a DOCX from it (standard library + PIL only)
lib/pruefe_docx.py     validates the DOCX before Pages ever sees it
lib/to_pages.js        has Pages save it natively and export other formats
lib/report.py          reconciliation, status and the JSON report
lib/safe_move.py       never-overwrite move into the target folder
lib/diff_manifest.py   comparison with the last export (--status)
lib/zeitplan.sh        sets up and removes the launchd schedule
work/                  intermediate state and manifest (safe to delete)
logs/                  one log and one JSON report per run
tests/                 mock-based tests, fakes, mutation and secret checks
docs/                  report schema, test guide
```

### Why the detour through DOCX

The `.pages` format is proprietary; only Pages itself can write it reliably.
DOCX is the least lossy path there: Pages imports headings, page breaks, lists,
tables and embedded images cleanly. The final step is done by Pages itself via
automation.

### Why the file briefly lands in the Pages folder

Pages comes from the App Store and runs in a sandbox — it cannot write to an
arbitrary directory. So it saves into its own iCloud folder first, and the
script then moves the finished file to "Apple Notes Export".

## License

MIT — see [LICENSE](LICENSE).
