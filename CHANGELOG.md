# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/). Versioning: [SemVer](https://semver.org/).
Release 0.2.0 is the first tagged release. It contains the quality, security and
reliability hardening merged in
[#1](https://github.com/DanielEnki420/apple-notes-to-pages/pull/1), against `main`
at `f858693`.

## [Unreleased]

### Fixed
- EPUB metadata followed no setting: language was always `de` and the author
  always "Apple Notizen". They now follow the document language (`--lang` /
  system language): `en` → "Apple Notes" / "Apple Notes Export", `de` →
  "Apple Notizen" / "Apple Notes Gesamtexport"; the title matches the file name.
  Whether Pages writes these properties into the EPUB is unverified on real
  Pages (mock tests only).

## [0.2.0] — 2026-12-04

### Changed (behaviour that scripts may notice)
- **Exit codes now mean something.** `0` complete, `1` failed, `2` usage error,
  `3` partial (notes or requested outputs missing). Before, almost every run
  that got as far as the summary exited `0`.
- Password-protected notes are reported as **skipped** (`locked`) instead of
  being counted as exported. A run in which *every* note was skipped (only
  locked notes, only excluded folders) is a `failure` (`nothing_exported`), not
  a success; the console no longer says "Complete" when notes were skipped.
- The "Recently Deleted" folder is recognised by the localized names from Notes'
  own localization table (`lib/trash_names.py`: English, German, Italian always,
  plus the system languages) instead of the English name only.
- A requested output that is missing (PDF, EPUB, … or Pages itself with DOCX
  fallback) makes the run `partial_failure` instead of "Complete".
- Stricter option validation: `--at` must be `00:00`–`23:59` (`29:00` and
  multi-line values were accepted before), `--formats` must be a plain
  comma-separated list.
- `work/` and `logs/` are created owner-only (`0700`/`0600`); existing ones are
  tightened.
- Log files no longer contain note titles (the console summary still does).

### Added
- **JSON export report** per run: `logs/export_<timestamp>.report.json`, schema in
  `docs/export-report.schema.json`, validated by `lib/report.py`; counters always
  add up to `notes_detected`.
- `lib/safe_move.py`: atomic "fail if it exists" move (`renamex_np` +
  `RENAME_EXCL`), numbering `Name (2)`, no fallback that could replace a file.
- Visible placeholders in the document for images and attachments that could not
  be included; such notes count as *partial*.
- Detection of attachments Notes reports but that never arrive in the note text
  (heuristic, unverified on real data).
- Target-folder write probe before reading any note.
- Test suite (`tests/`, standard library only): unit, mock-based integration, JS
  harness, mutation check, secret scan. GitHub Actions workflow `CI`.
- `SECURITY.md`, `docs/TESTING.md`, this changelog; README sections for exit
  codes, supported content, troubleshooting and safe retry (EN/DE).

### Fixed
- **False success** when the DOCX could not be copied to the target (unwritable
  folder): the run reported "Complete" and exit 0 with nothing stored.
- **False success** when a note's text could not be read (`warning` in the
  manifest was ignored) and when lost images were never reported.
- A second start deleted the running export's lock; `--status` and `--cleanup`
  could do the same or remove work files mid-run. The lock is now atomic, token
  based and only released by its owner.
- `to_pages.js` exported PDF/EPUB/… to `<name>.<ext>` in Pages' folder and could
  **overwrite a user's file** of that name; it now uses a unique per-run name and
  never overwrites. A Pages export that kept growing past the wait limit was
  reported as finished.
- A project path containing `'` silently broke the note counting.
- A single `"` in a link or a `U+FFFE` character in one note made the whole
  document invalid and aborted the export; links are percent-encoded and illegal
  XML characters are removed per note.
- A stale `manifest.json` from an earlier run could be reused when reading
  failed; manifest entries are validated (no `../`, integer index).
- Aborting (Ctrl-C, `kill`) left Pages automation running and staging files in
  Pages' folder; cleanup now removes exactly this run's files, and the abort
  message is shown even while Pages is being driven.
- `--status`/`--cleanup` no longer create the iCloud target folder.

### Known limitations
- Real Apple Notes/Pages end-to-end behaviour was **not** re-verified in this
  change (mock-based tests only). See `docs/TESTING.md` for the manual checklist.
- Trash detection is by name only (Notes.sdef has no trash property or folder
  type). That Notes shows the folder under the name from its localization table
  is derived, not checked against a real Notes account.
