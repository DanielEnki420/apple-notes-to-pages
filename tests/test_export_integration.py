"""Mock-based integration tests of the complete export-notes pipeline.

LEVEL: mock integration. The real bash script, the real Python modules and the
real filesystem are used; Apple Notes/Pages (osascript) and launchd are replaced
by fakes in tests/fakes. These tests prove how export-notes REACTS to specific
Notes/Pages behaviour; they are NOT evidence that a real Apple Notes -> Pages
export works (see docs/TESTING.md for the manual end-to-end checklist).
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import Sandbox, note, make_fixture, ROOT  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, 'lib'))
import report as R  # noqa: E402


def simple(n=2, **kw):
    return [note(i, 'Notiz %d' % i, '<div>Inhalt %d</div>' % i, **kw) for i in range(n)]


class Base(Sandbox):
    def setUp(self):
        super().setUp()
        # Safety net: the mocks must shadow the real binaries, always.
        for tool in ('osascript', 'launchctl'):
            r = subprocess.run(['which', tool], env=self.env(), capture_output=True, text=True)
            self.assertTrue(r.stdout.strip().startswith(os.path.join(ROOT, 'tests', 'fakes')),
                            'mock for %s is not first in PATH' % tool)

    def fixture_with(self, notes, **kw):
        make_fixture(self.fixture, notes, **kw)

    def only_report(self):
        reps = self.reports()
        self.assertEqual(len(reps), 1, 'expected exactly one report')
        R.validate_report(reps[0])            # scenario 17: every report is consistent
        return reps[0]

    def staged_leftovers(self):
        if not os.path.isdir(self.pages_box):
            return []
        return [n for n in os.listdir(self.pages_box) if n.startswith('export-notes-stage-')]


class TestSuccess(Base):
    def test_docx_export_success(self):  # scenario 1
        self.fixture_with(simple(3))
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rep = self.only_report()
        self.assertEqual((rep['status'], rep['notes_detected'], rep['exported_complete']), ('success', 3, 3))
        self.assertEqual(self.dest_files(), ['Apple Notes Export.docx'])
        self.assertIn('Complete', p.stdout)

    def test_pages_and_pdf_via_mock_pages(self):
        self.fixture_with(simple(2))
        p = self.run_export('--formats', 'pages,pdf')
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.dest_files(), ['Apple Notes Export.pdf', 'Apple Notes Export.pages'][::-1][::-1]
                         if False else sorted(['Apple Notes Export.pdf', 'Apple Notes Export.pages']))
        self.assertEqual(self.staged_leftovers(), [])
        self.assertEqual({o['format'] for o in self.only_report()['outputs']}, {'pages', 'pdf'})

    def test_empty_note_exports_as_complete(self):  # scenario 4
        self.fixture_with([note(0, 'Leer', '')])
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 0)
        self.assertEqual(self.only_report()['exported_complete'], 1)

    def test_unicode_and_special_characters_in_notes(self):  # scenarios 6, 7
        titles = ['Ümläute äöüß', '日本語のノート', 'a/b\\c:d*e?f"g<h>i|j', 'emoji 🎉', '../../etc/passwd',
                  "it's $HOME `id` $(id) ; & |", ' ', '.hidden']
        self.fixture_with([note(i, t, '<div>%s</div>' % t.replace('<', '&lt;').replace('>', '&gt;'))
                           for i, t in enumerate(titles)])
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.only_report()['exported_complete'], len(titles))
        self.assertEqual(self.dest_files(), ['Apple Notes Export.docx'])   # titles never become filenames

    def test_duplicate_note_titles_do_not_collide(self):  # scenario 5
        self.fixture_with([note(i, 'Neue Notiz', '<div>%d</div>' % i) for i in range(5)])
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 0)
        self.assertEqual(self.only_report()['exported_complete'], 5)

    def test_project_path_with_special_characters(self):  # scenario 6/14
        weird = os.path.join(self.tmp, "o'brien \"q\" $x & <y> Ünï")
        shutil.copytree(self.proj, weird)
        self.fixture_with(simple(2))
        p = self.run_export('--docx', proj=weird)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn('2 notes read, 0 read errors', p.stdout)
        self.assertEqual(self.only_report_in(weird)['status'], 'success')

    def only_report_in(self, proj):
        reps = self.reports(proj)
        self.assertEqual(len(reps), 1)
        R.validate_report(reps[0])
        return reps[0]

    def test_test_mode_passes_limit_and_is_flagged(self):
        self.fixture_with(simple(2))
        p = self.run_export('--test', '--docx')
        self.assertEqual(p.returncode, 0)
        with open(self.call_log) as fh:
            self.assertRegex(fh.read(), r'extract\.js .* 3 ')
        self.assertIn('test_mode_limited', [w['code'] for w in self.only_report()['warnings']])


class TestFailures(Base):
    def test_notes_read_failure_is_failure_not_success(self):  # scenario 2
        self.fixture_with(simple(2))
        p = self.run_export('--docx', FAKE_EXTRACT='fail')
        self.assertEqual(p.returncode, 1)
        rep = self.only_report()
        self.assertEqual(rep['status'], 'failure')
        self.assertIn('notes_read_failed', [e['code'] for e in rep['errors']])
        self.assertEqual(self.dest_files(), [])
        self.assertNotIn('Complete', p.stdout)

    def test_missing_automation_permission(self):  # scenario 10
        self.fixture_with(simple(1))
        p = self.run_export('--docx', FAKE_NOTES_ACCESS='denied')
        self.assertEqual(p.returncode, 1)
        self.assertIn('Automation', p.stdout)
        rep = self.only_report()
        self.assertEqual(rep['status'], 'failure')
        self.assertIn('notes_access_denied', [e['code'] for e in rep['errors']])
        self.assertEqual(self.dest_files(), [])

    def test_stale_manifest_from_earlier_run_is_not_reused(self):
        self.fixture_with(simple(2))
        self.assertEqual(self.run_export('--docx').returncode, 0)
        shutil.rmtree(self.dest)
        p = self.run_export('--docx', FAKE_EXTRACT='fail')
        self.assertEqual(p.returncode, 1)
        self.assertEqual(self.dest_files(), [])

    def test_extraction_that_silently_writes_nothing_never_reuses_old_data(self):  # scenario 16
        self.fixture_with(simple(2))
        self.assertEqual(self.run_export('--docx').returncode, 0)
        shutil.rmtree(self.dest)
        p = self.run_export('--docx', FAKE_EXTRACT='silent')   # exit 0, but no manifest this time
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertEqual(self.dest_files(), [])
        self.assertIn('manifest_unreadable', [e['code'] for r in self.reports()[-1:] for e in r['errors']])

    def test_corrupt_manifest(self):  # scenario 16
        self.fixture_with(simple(1))
        with open(os.path.join(self.fixture, 'manifest.json'), 'w') as fh:
            fh.write('{ not json')
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 1)
        rep = [r for r in self.reports()][0]
        self.assertIn('manifest_unreadable', [e['code'] for e in rep['errors']])

    def test_unwritable_target_folder(self):  # scenario 9
        self.fixture_with(simple(1))
        os.makedirs(self.dest)
        os.chmod(self.dest, 0o500)
        self.addCleanup(os.chmod, self.dest, 0o700)
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 1)
        rep = self.only_report()
        self.assertEqual(rep['status'], 'failure')
        self.assertIn('target_not_writable', [e['code'] for e in rep['errors']])
        self.assertNotIn('Complete', p.stdout)

    def test_target_is_a_file_not_a_directory(self):  # scenario 8
        self.fixture_with(simple(1))
        with open(self.dest, 'w') as fh:
            fh.write('i am a file')
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 1)
        with open(self.dest) as fh:
            self.assertEqual(fh.read(), 'i am a file')

    def test_icloud_drive_missing(self):  # scenario 8
        self.fixture_with(simple(1))
        shutil.rmtree(os.path.join(self.home, 'Library'))
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 1)
        self.assertIn('icloud_unavailable', [e['code'] for e in self.only_report()['errors']])

    def test_target_vanishes_midway_is_reported(self):
        """Disk-full / unmounted style failure at the very last step."""
        self.fixture_with(simple(1))
        bad = os.path.join(self.tmp, 'bin'); os.makedirs(bad)
        with open(os.path.join(bad, 'cp'), 'w') as fh:
            fh.write('#!/bin/bash\necho "cp: No space left on device" >&2\nexit 1\n')
        os.chmod(os.path.join(bad, 'cp'), 0o755)
        p = self.run_export('--docx', PATH=bad + os.pathsep + os.path.join(ROOT, 'tests', 'fakes')
                            + os.pathsep + os.environ['PATH'])
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertEqual(self.only_report()['status'], 'failure')
        self.assertNotIn('Complete', p.stdout)
        self.assertEqual(self.dest_files(), [])


class TestPartial(Base):
    def test_lost_image_is_partial_with_exit_3(self):  # scenario 3, 13
        self.fixture_with([note(0, 'Mit Bild', '<div><img src="https://x.example/a.png"></div>'),
                           note(1, 'Ok', '<div>fine</div>')])
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 3, p.stdout)
        rep = self.only_report()
        self.assertEqual((rep['status'], rep['exported_complete'], rep['exported_partial']),
                         ('partial_failure', 1, 1))
        self.assertIn('INCOMPLETE', p.stdout)
        self.assertNotIn('Complete:', p.stdout)

    def test_unreadable_note_text_is_partial(self):
        self.fixture_with([note(0, 'A', '<div>x</div>'), note(1, 'B', '', warning='body read failed')])
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 3)
        self.assertEqual(self.only_report()['exported_partial'], 1)

    def test_read_errors_make_it_partial(self):
        self.fixture_with(simple(2), errors=[{'folder': 'F', 'index': 7, 'stage': 'zugriff',
                                               'message': 'not addressable'}])
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 3)
        rep = self.only_report()
        self.assertEqual((rep['notes_detected'], rep['failed']), (3, 1))

    def test_locked_and_excluded_folder_notes_are_skipped_not_hidden(self):
        self.fixture_with([note(0, 'A', '<div>x</div>'), note(1, 'Locked', '', locked=True)],
                          skipped=[{'folder': 'Recently Deleted', 'account': 'x', 'count': 3,
                                    'reason': 'per Konfiguration ausgeschlossen'}])
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 0)
        rep = self.only_report()
        self.assertEqual((rep['notes_detected'], rep['skipped'], rep['exported_complete']), (5, 4, 1))
        self.assertIn('deliberately skipped', p.stdout)

    def test_skipped_notes_are_not_presented_as_complete(self):
        self.fixture_with([note(0, 'A', '<div>x</div>'), note(1, 'Locked', '', locked=True)])
        p = self.run_export('--docx')
        rep = self.only_report()
        self.assertEqual((rep['status'], rep['skipped'], rep['exported_complete']), ('success', 1, 1))
        self.assertIn('NOT complete', p.stdout)
        self.assertNotIn('Complete:', p.stdout)
        self.assertIn('locked', [w['code'] for w in rep['warnings']])
        self.assertEqual([n['status'] for n in rep['incomplete_notes']], ['skipped'])

    def test_only_excluded_folder_notes_is_a_failure_not_success(self):
        self.fixture_with([], skipped=[{'folder': 'Recently Deleted', 'account': 'x', 'count': 3,
                                        'reason': 'per Konfiguration ausgeschlossen'}])
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 1, p.stdout)
        rep = self.only_report()
        self.assertEqual((rep['status'], rep['skipped'], rep['exported_complete']), ('failure', 3, 0))
        self.assertIn('nothing_exported', [e['code'] for e in rep['errors']])
        self.assertNotIn('Complete', p.stdout.replace('NOT complete', ''))

    def test_only_locked_notes_is_a_failure_not_success(self):
        self.fixture_with([note(0, 'Locked', '', locked=True)])
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertEqual(self.only_report()['status'], 'failure')

    def test_trash_folder_names_are_passed_to_extract_in_every_language(self):
        self.fixture_with(simple(1))
        self.run_export('--docx', EXPORT_NOTES_SYSLANGS='fr-FR')
        with open(self.call_log, encoding='utf-8') as fh:
            calls = [l for l in fh if 'extract.js' in l]
        self.assertTrue(calls)
        for name in ('Recently Deleted', 'Zuletzt gelöscht', 'Eliminate'):
            self.assertIn(name, calls[0])

    def test_document_language_is_passed_to_pages(self):
        for lang in ('en', 'de'):
            self.fixture_with(simple(1))
            self.run_export('--formats', 'pages,epub', '--lang', lang)
            with open(self.call_log, encoding='utf-8') as fh:
                call = [l.rstrip('\n') for l in fh if 'to_pages.js' in l][-1]
            self.assertTrue(call.endswith(' ' + lang), call)

    def test_requested_pdf_missing_is_partial(self):  # scenario 3/16
        self.fixture_with(simple(1))
        p = self.run_export('--formats', 'pages,pdf', FAKE_PAGES='fmtfail')
        self.assertEqual(p.returncode, 3)
        rep = self.only_report()
        self.assertEqual(rep['status'], 'partial_failure')
        self.assertEqual(self.dest_files(), ['Apple Notes Export.pages'])
        self.assertEqual(self.staged_leftovers(), [])

    def test_pages_claims_success_without_a_file(self):  # scenario 16
        self.fixture_with(simple(1))
        p = self.run_export('--formats', 'pages', FAKE_PAGES='nofile')
        self.assertEqual(p.returncode, 3)
        rep = self.only_report()
        self.assertIn('pages_fallback_docx', [w['code'] for w in rep['warnings']])
        self.assertEqual(self.dest_files(), ['Apple Notes Export.docx'])

    def test_pages_error_falls_back_to_docx_but_is_not_success(self):  # scenario 16
        self.fixture_with(simple(1))
        p = self.run_export('--formats', 'pages', FAKE_PAGES='fail')
        self.assertEqual(p.returncode, 3)
        self.assertEqual(self.dest_files(), ['Apple Notes Export.docx'])
        self.assertNotIn('Complete:', p.stdout)

    def test_pages_not_installed_is_partial_for_pages_request(self):
        self.fixture_with(simple(1))
        p = self.run_export('--formats', 'pages', FAKE_PAGES_INSTALLED='false')
        self.assertEqual(p.returncode, 3)
        self.assertEqual(self.dest_files(), ['Apple Notes Export.docx'])

    def test_explicit_docx_request_without_pages_is_success(self):
        self.fixture_with(simple(1))
        p = self.run_export('--docx', FAKE_PAGES_INSTALLED='false')
        self.assertEqual(p.returncode, 0)


class TestNoOverwrite(Base):
    def test_existing_target_files_survive(self):  # scenario 12
        self.fixture_with(simple(1))
        os.makedirs(self.dest)
        for name in ('Apple Notes Export.docx', 'Apple Notes Export (2).docx'):
            with open(os.path.join(self.dest, name), 'w') as fh:
                fh.write('USER DATA ' + name)
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 0)
        self.assertEqual(self.dest_files(), ['Apple Notes Export (2).docx', 'Apple Notes Export (3).docx',
                                             'Apple Notes Export.docx'])
        for name in ('Apple Notes Export.docx', 'Apple Notes Export (2).docx'):
            with open(os.path.join(self.dest, name)) as fh:
                self.assertEqual(fh.read(), 'USER DATA ' + name)

    def test_existing_pages_package_directory_is_not_nested_into(self):
        self.fixture_with(simple(1))
        pkg = os.path.join(self.dest, 'Apple Notes Export.pages')
        os.makedirs(pkg)
        with open(os.path.join(pkg, 'keep'), 'w') as fh:
            fh.write('keep')
        p = self.run_export('--formats', 'pages')
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(os.listdir(pkg), ['keep'])
        self.assertIn('Apple Notes Export (2).pages', self.dest_files())

    def test_foreign_file_in_pages_container_is_never_touched(self):
        self.fixture_with(simple(1))
        os.makedirs(self.pages_box)
        mine = os.path.join(self.pages_box, 'Apple Notes Export.pdf')
        with open(mine, 'w') as fh:
            fh.write('MY OWN PDF')
        p = self.run_export('--formats', 'pages,pdf')
        self.assertEqual(p.returncode, 0, p.stdout)
        with open(mine) as fh:
            self.assertEqual(fh.read(), 'MY OWN PDF')


class TestInterruption(Base):
    def test_sigterm_during_pages_leaves_nothing_behind(self):  # scenario 11
        self.fixture_with(simple(1))
        outfile = os.path.join(self.tmp, 'interrupted.out')
        out_fh = open(outfile, 'w')       # a file, not a pipe: orphaned fakes must not block us
        self.addCleanup(out_fh.close)
        proc = subprocess.Popen([os.path.join(self.proj, 'export-notes'), '--formats', 'pages'],
                                env=self.env(FAKE_PAGES='hang'), stdout=out_fh,
                                stderr=subprocess.STDOUT, text=True, start_new_session=True)
        try:
            for _ in range(100):                        # wait until the half-written file exists
                time.sleep(0.1)
                if self.staged_leftovers():
                    break
            self.assertTrue(self.staged_leftovers(), 'staging file never appeared')
            proc.send_signal(signal.SIGTERM)
            proc.wait(timeout=20)
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        with open(outfile) as fh:
            out = fh.read()
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(self.staged_leftovers(), [])
        self.assertEqual(self.dest_files(), [])
        self.assertIn('unchanged', out)
        self.assertFalse(os.path.exists(os.path.join(self.proj, 'work', '.laeuft.pid')))
        self.assertEqual(self.only_report()['status'], 'failure')

    def test_cleanup_only_removes_own_staging_names(self):
        """A leftover with a different token must survive another run's cleanup."""
        self.fixture_with(simple(1))
        os.makedirs(self.pages_box)
        other = os.path.join(self.pages_box, 'export-notes-stage-1-deadbeef.pages')
        with open(other, 'w') as fh:
            fh.write('someone else')
        unrelated = os.path.join(self.pages_box, 'My Document.pages')
        with open(unrelated, 'w') as fh:
            fh.write('mine')
        self.assertEqual(self.run_export('--formats', 'pages').returncode, 0)
        self.assertTrue(os.path.exists(other))
        self.assertTrue(os.path.exists(unrelated))


class TestLockAndModes(Base):
    def lock(self):
        return os.path.join(self.proj, 'work', '.laeuft.pid')

    def hold_foreign_lock(self):
        os.makedirs(os.path.join(self.proj, 'work'), exist_ok=True)
        sleeper = subprocess.Popen(['sleep', '30'])
        self.addCleanup(sleeper.wait)      # registered first = runs last: reap after kill
        self.addCleanup(sleeper.kill)
        with open(self.lock(), 'w') as fh:
            fh.write('%d some-token\n' % sleeper.pid)
        return sleeper

    def test_second_run_is_refused_and_keeps_the_foreign_lock(self):
        self.fixture_with(simple(1))
        self.hold_foreign_lock()
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 1)
        self.assertIn('already running', p.stdout)
        self.assertTrue(os.path.exists(self.lock()))
        self.assertEqual(self.dest_files(), [])

    def test_status_does_not_remove_a_running_exports_lock(self):
        self.fixture_with(simple(1))
        self.hold_foreign_lock()
        os.makedirs(os.path.join(self.proj, 'work'), exist_ok=True)
        with open(os.path.join(self.proj, 'work', '.letzter_export.json'), 'w') as fh:
            json.dump({'notes': []}, fh)
        self.run_export('--status')
        self.assertTrue(os.path.exists(self.lock()))

    def test_cleanup_refuses_while_an_export_runs(self):
        self.hold_foreign_lock()
        work_all = os.path.join(self.proj, 'work', 'all')
        os.makedirs(work_all)
        p = self.run_export('--cleanup')
        self.assertEqual(p.returncode, 1)
        self.assertTrue(os.path.isdir(work_all))

    def test_stale_lock_of_dead_process_is_replaced(self):
        self.fixture_with(simple(1))
        os.makedirs(os.path.join(self.proj, 'work'))
        dead = subprocess.Popen(['true']); dead.wait()
        with open(self.lock(), 'w') as fh:
            fh.write('%d stale\n' % dead.pid)
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertFalse(os.path.exists(self.lock()))

    def test_lock_is_released_after_normal_and_failed_runs(self):
        self.fixture_with(simple(1))
        self.run_export('--docx')
        self.assertFalse(os.path.exists(self.lock()))
        self.run_export('--docx', FAKE_EXTRACT='fail')
        self.assertFalse(os.path.exists(self.lock()))

    def test_status_does_not_create_icloud_folder(self):
        self.fixture_with(simple(1))
        os.makedirs(os.path.join(self.proj, 'work'))
        self.run_export('--status')
        self.assertFalse(os.path.exists(self.dest))

    def test_cleanup_removes_intermediate_note_files_only(self):
        self.fixture_with(simple(2))
        self.assertEqual(self.run_export('--docx').returncode, 0)
        self.assertTrue(os.path.exists(os.path.join(self.proj, 'work', 'all', 'notes', '00000.html')))
        self.assertEqual(self.run_export('--cleanup').returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.proj, 'work', 'all')))
        self.assertEqual(self.dest_files(), ['Apple Notes Export.docx'])
        self.assertEqual(len(self.reports()), 1)       # JSON reports carry no private data and stay


class TestPrivacyAndPermissions(Base):
    SENTINELS = ['STRENG-GEHEIM-TITEL-4711', 'STRENG-GEHEIM-INHALT-4711']

    def all_text(self, root):
        out = []
        for base, _, files in os.walk(root):
            for f in files:
                try:
                    with open(os.path.join(base, f), encoding='utf-8', errors='replace') as fh:
                        out.append((os.path.join(base, f), fh.read()))
                except OSError:
                    pass
        return out

    def test_no_note_content_or_titles_in_logs_or_report(self):  # scenario 18
        self.fixture_with([note(0, self.SENTINELS[0], '<div>%s</div>' % self.SENTINELS[1]),
                           note(1, 'x ' + self.SENTINELS[0], '<div><img src="https://e.example/x.png"></div>'),
                           note(2, 'Locked ' + self.SENTINELS[0], '', locked=True),
                           note(3, 'Unreadable ' + self.SENTINELS[0], '', warning='body read failed')])
        for args, env in ((['--docx'], {}), (['--formats', 'pages,pdf'], {'FAKE_PAGES': 'fmtfail'}),
                          (['--docx'], {'FAKE_EXTRACT': 'fail'})):
            self.run_export(*args, **env)
        logs = os.path.join(self.proj, 'logs')
        self.assertTrue(os.listdir(logs))
        for path, text in self.all_text(logs):
            for s in self.SENTINELS:
                self.assertNotIn(s, text, 'private content leaked into %s' % path)

    def test_console_shows_titles_only_to_the_user(self):
        self.fixture_with([note(0, self.SENTINELS[0], '', locked=True)])
        p = self.run_export('--docx')
        self.assertIn(self.SENTINELS[0], p.stdout)

    def test_work_and_logs_are_private(self):
        self.fixture_with(simple(1))
        self.assertEqual(self.run_export('--docx').returncode, 0)
        for rel in ('work', 'logs', 'work/all', 'work/all/notes'):
            self.assertEqual(os.stat(os.path.join(self.proj, rel)).st_mode & 0o077, 0, rel)
        for path, _ in self.all_text(os.path.join(self.proj, 'work')) + self.all_text(os.path.join(self.proj, 'logs')):
            self.assertEqual(os.stat(path).st_mode & 0o077, 0, path)

    def test_existing_world_readable_dirs_are_tightened(self):
        self.fixture_with(simple(1))
        os.makedirs(os.path.join(self.proj, 'logs'), mode=0o755)
        os.chmod(os.path.join(self.proj, 'logs'), 0o755)
        self.run_export('--docx')
        self.assertEqual(os.stat(os.path.join(self.proj, 'logs')).st_mode & 0o077, 0)

    def test_no_network_tools_are_invoked(self):
        self.fixture_with(simple(1))
        bindir = os.path.join(self.tmp, 'netbin'); os.makedirs(bindir)
        marker = os.path.join(self.tmp, 'net-called')
        for tool in ('curl', 'wget', 'nc', 'ssh', 'scp', 'ftp'):
            with open(os.path.join(bindir, tool), 'w') as fh:
                fh.write('#!/bin/bash\necho %s >> "%s"\nexit 1\n' % (tool, marker))
            os.chmod(os.path.join(bindir, tool), 0o755)
        self.run_export('--docx', PATH=bindir + os.pathsep + os.path.join(ROOT, 'tests', 'fakes')
                        + os.pathsep + os.environ['PATH'])
        self.assertFalse(os.path.exists(marker))


class TestInjection(Base):
    """AppleScript / shell injection attempts via notes, folders and options."""

    def canary(self):
        return os.path.join(self.tmp, 'CANARY')

    def test_payloads_in_titles_and_folders_do_not_execute(self):  # scenario 14
        c = self.canary()
        payloads = ['"; do shell script "touch %s"; "' % c, '$(touch %s)' % c, '`touch %s`' % c,
                    "'; touch %s; '" % c, '\\"; touch %s' % c]
        self.fixture_with([note(i, p, '<div>%s</div>' % p.replace('"', '&quot;'), folder=p)
                           for i, p in enumerate(payloads)])
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertFalse(os.path.exists(c))

    def test_malicious_option_values_are_rejected_without_execution(self):
        c = self.canary()
        bad = [('--formats', 'pages;touch %s' % c), ('--formats', '$(touch %s)' % c),
               ('--order', '$(touch %s)' % c), ('--quality', '`touch %s`' % c),
               ('--schedule', 'daily;touch %s' % c), ('--formats', 'pages pdf'),
               ('--order', 'diary\nreverse')]
        for opt, val in bad:
            with self.subTest(opt=opt, val=val):
                p = self.run_export(opt, val)
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                self.assertFalse(os.path.exists(c))
        p = self.run_export('--no-such-option')
        self.assertEqual(p.returncode, 2)

    def test_schedule_time_is_validated_strictly(self):  # P1: 29:00 was accepted before
        for bad in ('29:00', '24:00', '20:60', '2:00', '20:00\nfoo', '20:00 ', ' 20:00', 'ab:cd',
                    '20:00\n1+a[$(touch %s)]' % self.canary(), ''):
            with self.subTest(time=bad):
                p = self.run_export('--schedule', 'daily', '--at', bad)
                self.assertEqual(p.returncode, 2, p.stdout)
        self.assertFalse(os.path.exists(self.canary()))
        self.assertFalse(os.path.exists(os.path.join(self.home, 'Library', 'LaunchAgents')))

    def test_valid_schedule_times_accepted_with_mocked_launchd(self):
        for good in ('00:00', '03:30', '20:00', '23:59'):
            with self.subTest(time=good):
                p = self.run_export('--schedule', 'daily', '--at', good)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        with open(self.call_log) as fh:
            self.assertIn('launchctl bootstrap', fh.read())          # the MOCK, not real launchd

    def test_plist_escapes_xml_in_project_path(self):
        odd = os.path.join(self.tmp, 'a&b<c>d')
        shutil.copytree(self.proj, odd)
        p = self.run_export('--schedule', 'weekly', proj=odd)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        plist = os.path.join(self.home, 'Library', 'LaunchAgents', 'de.danielenki.apple-notes-export.plist')
        self.assertEqual(subprocess.run(['plutil', '-lint', plist], capture_output=True).returncode, 0)
        with open(plist, encoding='utf-8') as fh:
            self.assertIn('a&amp;b&lt;c&gt;d', fh.read())

    def test_schedule_failure_is_reported(self):
        p = self.run_export('--schedule', 'daily', FAKE_LAUNCHCTL='fail')
        self.assertNotEqual(p.returncode, 0)

    def test_manifest_traversal_via_pipeline(self):  # scenario 15
        secret = os.path.join(self.fixture, 'secret.html')
        e, h = note(0, 'T', '<div>x</div>')
        e['file'] = '../secret.html'
        self.fixture_with([(e, h)])
        with open(secret, 'w') as fh:
            fh.write('<div>TOPSECRET</div>')
        p = self.run_export('--docx')
        self.assertEqual(p.returncode, 1, p.stdout)                # nothing valid left to export
        self.assertEqual(self.only_report()['failed'], 1)


class TestReadOnlyGuarantee(Base):
    def test_extract_script_only_reads(self):
        """Static guard: extract.js must not call any mutating Notes verb."""
        with open(os.path.join(ROOT, 'lib', 'extract.js'), encoding='utf-8') as fh:
            code = fh.read()
        import re
        code = re.sub(r'/\*.*?\*/', '', code, flags=re.S)
        code = re.sub(r'//.*', '', code)
        for forbidden in (r'\.delete\(', r'\.make\(', r'\.move\(', r'\.duplicate\(', r'\.show\(',
                          r'\.body\s*=', r'\.name\s*=', r'\.lock\(', r'Notes\.(?:Note|Folder)\(\{'):
            self.assertIsNone(re.search(forbidden, code), forbidden)


if __name__ == '__main__':
    unittest.main()
