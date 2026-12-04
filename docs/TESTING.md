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
| **Unit** | `test_build_docx.py`, `test_report.py`, `test_safe_move.py`, `test_trash_names.py` | the Python modules, the real filesystem (`renamex_np`, permissions) | nothing needed | the logic: escaping, status rules, counters, no-overwrite moves |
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

## Manual real-macOS end-to-end test (synthetic notes only)

**Why isolation matters.** `export-notes` reads *every* note of *every* Notes
account of the macOS user it runs as — read-only, but it does read them, and
`--test` only means "the first 3 notes", which in your normal account are your
real ones. "A few throw-away notes in my normal account" is therefore **not** a
safe setup: your real notes would be read, written to `work/` as plain text and
put into the document. Nothing in the tool can tell test notes from real notes,
so the isolation has to come from the environment.

### Setup (once)

1. Use a **separate macOS user account** or a **macOS virtual machine** that has
   never held your notes. Notes data, iCloud sign-in and the Automation
   permission (TCC) are per user, so your normal account stays out of reach.
   Do not sign in with your real Apple ID there. The export needs iCloud Drive
   and the Pages iCloud container (it stops with `icloud_unavailable`
   otherwise), so the test account needs *some* iCloud sign-in — use a
   throw-away Apple ID. That is your decision; nothing here creates one.
2. In that account clone this repository and check out the branch.
3. When macOS asks whether the terminal may control Notes and Pages, allow it
   **in the test account only**. Do not weaken any macOS protection (TCC, SIP,
   sandbox); if a permission is refused the export must stop with exit `1`,
   which is a valid test result (step 7).

### Preflight — abort rules (counts only, no note content)

Run this in the test account, before the first export. It prints the account
names and note counts, nothing else (the same calls `lib/extract.js` uses; not
run by the assistant, so treat it as untested):

```bash
osascript -l JavaScript -e 'const N=Application("com.apple.Notes"); N.accounts().map(a=>a.name()+": "+a.notes.length).join("\n")'
```

**Stop and do not export** if the accounts are not the ones you created for the
test or the counts do not equal what you created (list below: 11 notes, 12 if
the trashed note is counted too). Any surprise means real notes are present.

### Synthetic notes to create by hand

Create exactly these in the test account (titles start with `E2E`), expected
result in the last column:

| # | Note | Expected |
|---|---|---|
| 1 | `E2E plain`: one line of text | complete |
| 2 | `E2E formatted`: heading, bold/italic, bullet list, numbered list, a 2×2 table, a link to `https://example.com` | complete; formatting in Pages is spot-checked (step 5) |
| 3 | `E2E image`: a picture inserted from Photos/File | complete if the image arrives; otherwise *partial* with a placeholder — either way it must be visible in the report |
| 4 | `E2E pdf`: a PDF attached | *partial*, placeholder in the document (attachment not included) |
| 5 | `E2E empty`: empty body | complete, marked "no displayable content" |
| 6–8 | three notes titled `E2E same` | all three present, table of contents adds the date |
| 9 | `E2E Ü/日本語 "x" & <y>` | complete, title intact |
| 10 | `E2E locked`: lock it with a password | *skipped* (`locked`) |
| 11 | a folder `E2E outer` with a subfolder `E2E inner` holding note `E2E nested` | recorded: present or missing (nested-folder support is unverified) |
| 12 | `E2E trash`: create, then delete it (it moves to the trash) | *skipped* (`excluded_folder`), not in the document |

Expect `partial_failure` / exit `3` because of #4 (and #3 if the image is lost).

### Steps

1. Preflight (above). The count must be 11 (notes 1–11) or 12 if Notes counts
   the trashed note too; record which. Any other number: stop.
2. `./export-notes --test`, then `./export-notes --formats pages,pdf`.
3. Check the exit code (`echo $?`) and `logs/*.report.json`: counters add up,
   `skipped` is 2 (locked + trash), `incomplete_notes` lists #4 (and #3 if
   lost), no titles in the report or the log.
4. Trash detection: confirm in Notes that the trash folder name is the one in
   the report's `excluded_folder` — repeat once after switching the test
   account's system language to German and to Italian (restart Notes). Record
   the folder names you actually see in Notes
   (`lib/trash_names.py` expects `Recently Deleted` / `Zuletzt gelöscht` /
   `Eliminate`); a mismatch means the name table is wrong for that language.
5. Open the `.pages` file: table of contents links work, every note has its
   heading, list/table/link formatting survived, the image is present (if it
   arrived), the Unicode title is intact, the three identical titles are all
   there with dates, placeholders stand where the PDF/image was not included.
6. Run the export a second time: the first files must be untouched and the new
   ones named `… (2).pages` / `… (2).pdf`; nothing foreign appears in Pages'
   iCloud folder (`export-notes-stage-*`).
7. Revoke Automation for the terminal (System Settings → Privacy & Security →
   Automation) and run again: clear message, exit `1`, no output file.
8. During an export with `--formats pages`, press Ctrl-C while Pages is working:
   no stage files remain in Pages' folder, Pages is not left with an open
   document from this run, the notes are unchanged.
9. Confirm in Apple Notes that no note was changed, moved or deleted.
10. Afterwards remove `work/` (`./export-notes --cleanup`) and, if you want, the
    test account.

Please record macOS version, Pages version, system language(s) and the outcome of
each step when reporting results. Until this has been done, nothing in this
repository is evidence for a working real-world export.
