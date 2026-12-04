# Testing

All automated tests use **synthetic notes only**. They never open, read or
modify your Apple Notes: a fake `osascript` (and a fake `launchctl`) in
`tests/fakes/` is put first in `PATH`, and each test runs in a throw-away copy of
the project with its own fake `HOME`.

## Running

```bash
python3 -m unittest discover -s tests -t . -v      # everything below, ~1 minute
python3 -m unittest tests.test_report              # one module
python3 tests/mutation_check.py                    # negative tests, a few minutes
python3 tests/secret_scan.py --history             # secret scan
shellcheck -S warning export-notes lib/zeitplan.sh # shell lint (brew install shellcheck)
```

Requirements: macOS, Python 3, `sips`/`plutil` (part of macOS). Node.js is
needed only for `tests/test_js.py`; without it those tests are *skipped* and the
runner says so — do not read a green run without Node as full coverage.

## What kind of test is what

| Level | Files | What is real | What is mocked | What it proves |
|---|---|---|---|---|
| **Unit** | `test_build_docx.py`, `test_report.py`, `test_safe_move.py` | the Python modules, the real filesystem (`renamex_np`, permissions) | nothing needed | the logic: escaping, status rules, counters, no-overwrite moves |
| **Mock-based unit (JS)** | `test_js.py` + `js_harness.js` | the code of `lib/extract.js` and `lib/to_pages.js` | Notes, Pages, the ObjC bridge, time (Node `vm`) | control flow when Notes/Pages misbehave (read errors, files that never settle, throws) |
| **Mock-based integration** | `test_export_integration.py` | the whole `export-notes` pipeline, Python modules, filesystem | `osascript`, `launchctl` (fakes) | how the pipeline *reacts* to scripted Notes/Pages behaviour: exit codes, report, no overwrite, cleanup, locks, privacy, injection |
| **Negative tests** | `mutation_check.py` | the tests themselves | — | that the tests fail when the code is deliberately broken |
| **Real macOS end-to-end** | *manual*, see below | everything | nothing | a real Notes → Pages export works |

**A passing mock-based test is not evidence of a successful real Apple Pages
export.** The fakes encode our understanding of how Notes and Pages behave; only
the manual checklist can confirm that understanding.

## Scenario coverage

| # | Scenario | Where |
|---|---|---|
| 1 | successful export | `TestSuccess` |
| 2 | failed export | `TestFailures`, `TestStatusMatrix` |
| 3 | partially successful export | `TestPartial`, `TestStatusMatrix` |
| 4 | empty note | `TestContent.test_empty_note…`, `TestSuccess` |
| 5 | duplicate names | `TestNoOverwrite`, `test_safe_move.py`, `TestSuccess.test_duplicate…` |
| 6 | special characters | `TestSuccess.test_unicode_and_special…`, `…project_path_with_special…` |
| 7 | Unicode / international text | `TestContent`, `TestExtract.test_unicode…` |
| 8 | invalid target directory | `TestFailures.test_target_is_a_file…`, `…icloud_drive_missing`, `test_safe_move.py` |
| 9 | missing write permission | `TestFailures.test_unwritable_target_folder`, `test_safe_move.py` |
| 10 | missing automation permission | `TestFailures.test_missing_automation_permission` |
| 11 | interrupted export | `TestInterruption` |
| 12 | existing target file | `TestNoOverwrite`, `test_safe_move.py` |
| 13 | invalid/unsupported attachments | `TestAttachmentsAndImages`, `TestPartial.test_lost_image…` |
| 14 | AppleScript / shell injection | `TestInjection`, `TestInjectionAndTraversal` |
| 15 | path traversal | `TestInjectionAndTraversal`, `TestInjection.test_manifest_traversal…`, `test_safe_move.py::TestCli`, `TestToPages.test_stage_name…` |
| 16 | faulty / missing application responses | `TestPartial` (Pages), `TestFailures` (corrupt/silent extraction), `TestToPages`, `TestExtract` |
| 17 | JSON report consistency | `test_report.py`, `Base.only_report()` validates every report in the integration tests |
| 18 | no private content in logs | `TestPrivacyAndPermissions`, `test_report.py::TestCli` |

## Negative tests (mutation check)

`tests/mutation_check.py` copies the project to a temp directory, injects one
defect at a time — a partial export reported as success, overwrite protection
switched off, wrong counters, a loosened input check, ignored output errors, an
unsafe path check, a lock that deletes foreign locks, titles in the log, a
missing `umask`, a wait that reports success on timeout, … — and runs the
related tests. Every mutation must be **killed** (tests fail). The working tree
is never touched.

Lesson recorded from the first run: a mutation can *survive* because two
independent defences protect the same thing (e.g. percent-encoding **and**
attribute escaping of link targets; a missing-file check in the shell **and** in
`safe_move.py`). Such a mutant is *equivalent*; the check was changed to remove
both defences, or replaced by a mutation of an unprotected behaviour.

## What CI can and cannot do

`.github/workflows/ci.yml` runs shellcheck, syntax checks, the secret scan, the
full mock-based test suite and the mutation check on `macos-latest`. A GitHub
hosted runner has no signed-in iCloud account, no Notes data, no Pages and no
Automation permission, so **a real end-to-end export cannot run in CI** and CI
does not pretend to.

## Manual real-macOS end-to-end checklist

Use a **separate test account or a few throw-away notes** — not your real notes.

1. Create in Apple Notes (iCloud account): a plain note, a formatted note
   (headings, bold/italic, bullet and numbered list, a table, a link), a note
   with an image, a note with a PDF attachment, an empty note, three notes named
   "Neue Notiz", a password-protected note, a note with a title like
   `Ü/日本語 "x" & <y>`, and a nested folder with a note.
2. `./export-notes --test` first, then `./export-notes --formats pages,pdf`.
3. Check: exit code (`echo $?`), the report in `logs/*.report.json`
   (`partial_failure`/`3` is expected because of the PDF attachment and, if your
   Notes reports it, other lost items; the locked note must appear as `skipped`),
   placeholders in the document where the PDF/image was not included.
4. Open the `.pages` file: table of contents links work, every note has its
   heading, list/table/link formatting survived, the image is present, Unicode
   title is intact, the three identical titles are all there with dates.
5. Run the export a second time: the first files must be untouched and the new
   ones named `… (2).pages` / `… (2).pdf`; nothing foreign appears in Pages'
   iCloud folder (`export-notes-stage-*`).
6. Revoke Automation for your terminal (System Settings → Privacy & Security →
   Automation) and run again: clear message, exit `1`, no output file.
7. During an export with `--formats pages`, press Ctrl-C while Pages is working:
   no stage files remain in Pages' folder, Pages is not left with an open
   document from this run, your notes are unchanged.
8. Confirm in Apple Notes that no note was changed, moved or deleted.
9. Note whether "Recently Deleted" is skipped on your system language and whether
   notes of nested folders are present in the document.

Please record macOS version, Pages version and the outcome when reporting results.
