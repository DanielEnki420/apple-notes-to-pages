#!/usr/bin/env python3
"""Negative tests / mutation check: do the tests notice deliberately broken code?

For each mutation a *temporary copy* of the project gets one defect injected,
then the relevant test selection runs. A mutation is KILLED when the tests fail
(good) and SURVIVED when they still pass (a gap in the tests). The working tree
is never modified. Exit code 1 if any mutation survives.

    python3 tests/mutation_check.py            # all mutations
    python3 tests/mutation_check.py M2 M7      # selected ones

Takes a few minutes: it runs mock-based integration tests per mutation.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable

REPORT = 'tests.test_report'
SAFE = 'tests.test_safe_move'
BUILD = 'tests.test_build_docx'
JS = 'tests.test_js'
INT = 'tests.test_export_integration'
TRASH = 'tests.test_trash_names'

ESC_ATTR_OLD = "return esc(t).replace('\"', '&quot;').replace(\"'\", '&apos;')"

# id, description, file, old, new, test selection (old/new may be lists of snippets)
MUTATIONS = [
    ('M1', 'partial export reported as success', 'lib/report.py',
     "status = 'partial_failure'", "status = 'success'", [REPORT, INT + '.TestPartial']),
    ('M2', 'exit code always 0 (failed export looks successful)', 'export-notes',
     'exit "$RC"', 'exit 0', [INT + '.TestPartial', INT + '.TestFailures']),
    ('M3', 'overwrite protection disabled in safe_move (RENAME_EXCL off)', 'lib/safe_move.py',
     'RENAME_EXCL = 0x00000004', 'RENAME_EXCL = 0x00000000', [SAFE, INT + '.TestNoOverwrite']),
    ('M4', 'overwrite protection disabled in export-notes (plain mv)', 'export-notes',
     'python3 "$HIER/lib/safe_move.py" "$1" "$ZIEL_ORDNER" "$ZIEL_NAME" "$2" 2>>"$LOG"',
     'mv -- "$1" "$ZIEL_ORDNER/$ZIEL_NAME.$2" && echo "$ZIEL_ORDNER/$ZIEL_NAME.$2"',
     [INT + '.TestNoOverwrite']),
    ('M5', 'wrong export counters: read errors not counted as failed', 'lib/report.py',
     "counts['failed'] += len(read_errors)", "counts['failed'] += 0",
     [REPORT, INT + '.TestPartial']),
    ('M6', 'missing input validation: schedule time regex loosened', 'export-notes',
     '^([01][0-9]|2[0-3]):[0-5][0-9]$', '^[0-2][0-9]:[0-5][0-9]', [INT + '.TestInjection']),
    ('M7', 'suppressed output errors: missing requested formats ignored', 'lib/report.py',
     "missing = [f for f in requested if f not in ok_formats]", "missing = []",
     [REPORT, INT + '.TestPartial']),
    ('M8', 'unsafe path handling: manifest file names not validated', 'lib/build_docx.py',
     "NOTE_FILE_RE = re.compile(r'^[0-9]{5,}\\.html$')", "NOTE_FILE_RE = re.compile(r'^.*$')",
     [BUILD + '.TestInjectionAndTraversal', INT + '.TestInjection']),
    ('M9', 'lock of a foreign run is deleted again', 'export-notes',
     'if [ "$HABE_SPERRE" = "1" ] && [ "$(cat "$SPERRE" 2>/dev/null)" = "$$ $SPERRE_TOKEN" ]; then',
     'if true; then', [INT + '.TestLockAndModes']),
    ('M10', 'note titles written to the log', 'lib/report.py',
     "render(report, titles, a.lang, redact=True,", "render(report, titles, a.lang, redact=False,",
     [REPORT, INT + '.TestPrivacyAndPermissions']),
    ('M11', 'umask removed: work/ and logs/ world-readable', 'export-notes',
     'umask 077\n', 'umask 022\n', [INT + '.TestPrivacyAndPermissions']),
    ('M12', 'Pages file wait reports success on timeout', 'lib/to_pages.js',
     "darf nicht als fertig gelten.\n  return false;", "darf nicht als fertig gelten.\n  return true;",
     [JS]),
    # Two independent defences protect the link target (percent-encoding and
    # attribute escaping). Removing only one is an *equivalent* mutant (first
    # run: it survived, correctly); the defect only exists when both are gone.
    ('M13', 'link targets neither percent-encoded nor attribute-escaped (XML injection)',
     'lib/build_docx.py',
     [ESC_ATTR_OLD, "self.add_hyperlink(quote(r.link.strip(), safe=URL_SAFE))"],
     ["return esc(t)", "self.add_hyperlink(r.link.strip())"],
     [BUILD + '.TestInjectionAndTraversal']),
    ('M14', 'manifest write failure ignored in extract.js', 'lib/extract.js',
     "if (!writeFile(workDir + '/manifest.json', JSON.stringify(manifest, null, 2))) {",
     "if (false) {", [JS]),
    ('M15', 'unreadable note text counted as complete', 'lib/build_docx.py',
     "urteil(res, 'partial', 'body_unreadable')", "urteil(res, 'complete', 'body_unreadable')",
     [BUILD, INT + '.TestPartial']),
    ('M16', 'staging cleanup disabled', 'export-notes',
     '  [[ "$STAGE_BASE" =~ ^export-notes-stage-[0-9]+-[a-f0-9]{8}$ ]] || return 0\n',
     '  return 0\n', [INT + '.TestInterruption', INT + '.TestPartial']),
    ('M17', 'lost images no longer counted as partial', 'lib/build_docx.py',
     "urteil(res, 'partial',\n                       'attachment_unsupported' if code",
     "urteil(res, 'complete',\n                       'attachment_unsupported' if code",
     [BUILD, INT + '.TestPartial']),
    ('M18', 'target writability probe removed (false success on unwritable target)', 'export-notes',
     '&& rm -f -- "$PROBE"; then', '&& rm -f -- "$PROBE" || true; then',
     [INT + '.TestFailures']),
    ('M19', 'report consistency check removed (sum mismatch accepted)', 'lib/report.py',
     "if summe != r['notes_detected']:", "if False:", [REPORT]),
    ('M20', 'stale manifest of an earlier run is reused when extraction writes nothing', 'export-notes',
     'rm -f -- "$WORK/manifest.json" "$WORK/report.json" "$WORK/outputs.tsv" "$WORK/stage.txt"\n',
     'rm -f -- "$WORK/outputs.tsv" "$WORK/stage.txt"\n', [INT + '.TestFailures']),
    ('M21', 'trash folder only recognised by its English name', 'lib/trash_names.py',
     "FEST = ['Recently Deleted', 'Zuletzt gelöscht', 'Eliminate']\nIMMER = ('en', 'de', 'it')",
     "FEST = ['Recently Deleted']\nIMMER = ('en',)", [TRASH, INT + '.TestPartial']),
    ('M22', 'export with every note skipped reported as success', 'lib/report.py',
     "if fatal or not ok_formats or counts['complete'] + counts['partial'] == 0:",
     "if fatal or not ok_formats or (counts['complete'] + counts['partial'] == 0 and counts['failed'] > 0):",
     [REPORT, INT + '.TestPartial']),
    ('M23', 'EPUB metadata language hardcoded again', 'lib/to_pages.js',
     "opt.language = meta.language;", "opt.language = 'de';", [JS + '.TestToPages']),
]


def run(selected):
    results = []
    for mid, desc, rel, old, new, targets in MUTATIONS:
        if selected and mid not in selected:
            continue
        tmp = tempfile.mkdtemp(prefix='ent-mut-')
        try:
            copy = os.path.join(tmp, 'p')
            shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(
                '.git', 'work', 'logs', '__pycache__'))
            path = os.path.join(copy, rel)
            with open(path, encoding='utf-8') as fh:
                src = fh.read()
            olds = old if isinstance(old, list) else [old]
            news = new if isinstance(new, list) else [new]
            if any(src.count(o) < 1 for o in olds):
                results.append((mid, desc, 'BROKEN-MUTATION (snippet not found)', 0))
                continue
            for o, nw in zip(olds, news):
                src = src.replace(o, nw)
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(src)
            t0 = time.time()
            proc = subprocess.run([PY, '-W', 'ignore', '-m', 'unittest'] + targets,
                                  cwd=copy, capture_output=True, text=True, timeout=900)
            verdict = 'SURVIVED' if proc.returncode == 0 else 'KILLED'
            failing = sorted({l.split(' ')[1] for l in proc.stderr.splitlines()
                              if l.startswith(('FAIL:', 'ERROR:'))})
            results.append((mid, desc, verdict, round(time.time() - t0), failing[:3]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        print('%-4s %-9s %s' % (results[-1][0], results[-1][2], desc), flush=True)
    print()
    killed = sum(1 for r in results if r[2] == 'KILLED')
    print('%d/%d mutations killed' % (killed, len(results)))
    bad = [r for r in results if r[2] != 'KILLED']
    for r in bad:
        print('NOT KILLED: %s %s — %s' % (r[0], r[1], r[2]))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(run(set(sys.argv[1:])))
