"""Tests for lib/extract.js and lib/to_pages.js through tests/js_harness.js.

LEVEL: mock-based unit tests (Node `vm` with scripted Notes/Pages objects).
Requires Node.js; skipped with a clear reason when it is missing. They show how
the scripts behave when Notes/Pages misbehave — not that real Apple apps work.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import ROOT  # noqa: E402

NODE = shutil.which('node')
HARNESS = os.path.join(ROOT, 'tests', 'js_harness.js')


@unittest.skipUnless(NODE, 'Node.js not installed — JS harness tests skipped')
class JsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='ent-js-')
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def harness(self, which, scenario):
        proc = subprocess.run([NODE, HARNESS, which], input=json.dumps(scenario),
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)


def n(i, **kw):
    d = {'id': 'x-coredata://s/%d' % i, 'name': 'Note %d' % i, 'body': '<div>body %d</div>' % i}
    d.update(kw)
    return d


class TestExtract(JsCase):
    def run_extract(self, folders, **kw):
        work = os.path.join(self.tmp, 'work')
        sc = {'workDir': work, 'accounts': [{'name': 'Synthetic', 'folders': folders}]}
        sc.update(kw)
        res = self.harness('extract', sc)
        manifest = None
        mp = os.path.join(work, 'manifest.json')
        if os.path.exists(mp):
            with open(mp, encoding='utf-8') as fh:
                manifest = json.load(fh)
        return res, manifest, work

    def test_notes_are_written_with_manifest(self):
        res, man, work = self.run_extract([{'name': 'Notes', 'notes': [n(0), n(1, attachments=2)]}])
        self.assertIsNone(res['threw'])
        self.assertEqual((man['total'], len(man['errors'])), (2, 0))
        self.assertEqual(man['notes'][1]['attachments'], 2)
        with open(os.path.join(work, 'notes', '00001.html'), encoding='utf-8') as fh:
            self.assertEqual(fh.read(), '<div>body 1</div>')

    def test_notes_application_is_never_modified(self):  # "never changes the notes"
        res, _, _ = self.run_extract([{'name': 'Notes', 'notes': [n(0), n(1, locked=True), n(2, bodyThrows=True)]}])
        self.assertEqual(res['mutations'], [])

    def test_unicode_survives(self):  # scenario 7
        res, man, work = self.run_extract([{'name': 'Ordner Ü', 'notes': [n(0, name='日本語 🎉', body='<div>äöü ß 日本語</div>')]}])
        with open(os.path.join(work, 'notes', '00000.html'), encoding='utf-8') as fh:
            self.assertIn('äöü ß 日本語', fh.read())
        self.assertEqual(man['notes'][0]['title'], '日本語 🎉')

    def test_body_read_failure_is_recorded_as_warning_not_dropped(self):
        res, man, _ = self.run_extract([{'name': 'Notes', 'notes': [n(0), n(1, bodyThrows=True)]}])
        self.assertEqual(man['total'], 2)
        self.assertIn('warning', man['notes'][1])
        self.assertNotIn('warning', man['notes'][0])

    def test_missing_value_body_of_unlocked_note_is_a_warning(self):
        res, man, _ = self.run_extract([{'name': 'Notes', 'notes': [n(0, body=None)]}])
        self.assertIn('missing value', man['notes'][0]['warning'])

    def test_deliberately_empty_body_is_not_a_warning(self):
        res, man, _ = self.run_extract([{'name': 'Notes', 'notes': [n(0, body='')]}])
        self.assertNotIn('warning', man['notes'][0])

    def test_locked_note_is_flagged_without_warning(self):
        res, man, _ = self.run_extract([{'name': 'Notes', 'notes': [n(0, locked=True, body=None)]}])
        self.assertTrue(man['notes'][0]['locked'])
        self.assertNotIn('warning', man['notes'][0])

    def test_excluded_folder_is_counted_not_exported(self):
        res, man, _ = self.run_extract(
            [{'name': 'Notes', 'notes': [n(0)]}, {'name': 'Recently Deleted', 'notes': [n(5), n(6), n(7)]}],
            skip='Recently Deleted')
        self.assertEqual(man['total'], 1)
        self.assertEqual((man['skipped'][0]['folder'], man['skipped'][0]['count']), ('Recently Deleted', 3))

    def test_several_trash_names_are_all_excluded(self):
        res, man, _ = self.run_extract(
            [{'name': 'Notes', 'notes': [n(0)]}, {'name': 'Zuletzt gelöscht', 'notes': [n(1), n(2)]},
             {'name': 'Eliminate', 'notes': [n(3)]}],
            skip='Recently Deleted,Zuletzt gelöscht,Eliminate')
        self.assertEqual(man['total'], 1)
        self.assertEqual(sum(s['count'] for s in man['skipped']), 3)

    def test_write_failure_is_reported_as_error(self):
        res, man, _ = self.run_extract([{'name': 'Notes', 'notes': [n(0), n(1)]}], failWrite='00001.html')
        self.assertEqual(len(man['errors']), 1)
        self.assertEqual(man['errors'][0]['stage'], 'schreiben')

    def test_unaddressable_note_is_reported(self):
        res, man, _ = self.run_extract([{'name': 'Notes', 'notes': [n(0, idFails=True), n(1)]}])
        self.assertEqual([e['stage'] for e in man['errors']], ['zugriff'])
        self.assertEqual(man['total'], 1)

    def test_collective_access_failure_falls_back_to_per_note(self):
        res, man, _ = self.run_extract([{'name': 'Notes', 'notes': [n(0), n(1)]}], collectFails=True)
        self.assertEqual((man['total'], len(man['errors'])), (2, 0))

    def test_limit_stops_early(self):
        res, man, _ = self.run_extract([{'name': 'A', 'notes': [n(0), n(1), n(2)]}, {'name': 'B', 'notes': [n(3)]}], limit=2)
        self.assertEqual(man['total'], 2)

    def test_meta_mode_never_reads_bodies(self):
        res, man, work = self.run_extract([{'name': 'Notes', 'notes': [n(0), n(1)]}], meta=True)
        self.assertEqual(res['bodyCalls'], 0)
        self.assertEqual(man['total'], 2)

    def test_manifest_write_failure_aborts(self):  # no silent stale-manifest reuse
        res, _, _ = self.run_extract([{'name': 'Notes', 'notes': [n(0)]}], failWrite='manifest.json')
        self.assertIn('manifest.json', res['threw'])

    def test_attachment_count_failure_is_null_not_crash(self):
        res, man, _ = self.run_extract([{'name': 'Notes', 'notes': [n(0, attachmentsThrow=True)]}])
        self.assertIsNone(man['notes'][0]['attachments'])


class TestToPages(JsCase):
    def scenario(self, **kw):
        docx = os.path.join(self.tmp, 'in.docx')
        sc = {'docx': docx, 'stageBase': 'export-notes-stage-1-abcdef12',
              'container': os.path.join(self.tmp, 'box'), 'formats': 'pages,pdf'}
        sc.update(kw)
        return sc

    def lines(self, res):
        return [l.split('\t') for l in (res['returned'] or '').split('\n') if l]

    def test_success_returns_all_formats_under_unique_name(self):
        res = self.harness('to_pages', self.scenario())
        self.assertIsNone(res['threw'], res)
        got = dict(self.lines(res))
        self.assertTrue(got['pdf'].endswith('export-notes-stage-1-abcdef12.pdf'))
        self.assertTrue(got['pages'].endswith('export-notes-stage-1-abcdef12.pages.pages-tef'))
        self.assertEqual(len(res['calls']['close']), 1)

    def test_export_that_never_settles_is_an_error_not_success(self):  # Pages writes forever
        res = self.harness('to_pages', self.scenario(exportMode={'PDF': 'grow'}))
        pdf = [l for l in self.lines(res) if l[0] == 'pdf'][0]
        self.assertTrue(pdf[1].startswith('FEHLER'), pdf)

    def test_pages_save_that_never_settles_is_an_error(self):
        res = self.harness('to_pages', self.scenario(saveMode='grow'))
        pages = [l for l in self.lines(res) if l[0] == 'pages'][0]
        self.assertTrue(pages[1].startswith('FEHLER'), pages)

    def test_export_without_file_is_an_error(self):
        res = self.harness('to_pages', self.scenario(exportMode={'PDF': 'nofile'}))
        self.assertTrue([l for l in self.lines(res) if l[0] == 'pdf'][0][1].startswith('FEHLER'))

    def test_save_without_file_is_an_error(self):
        res = self.harness('to_pages', self.scenario(saveMode='nofile'))
        self.assertTrue([l for l in self.lines(res) if l[0] == 'pages'][0][1].startswith('FEHLER'))

    def epub_meta(self, **kw):
        res = self.harness('to_pages', self.scenario(formats='epub', **kw))
        self.assertIsNone(res['threw'], res)
        return res['calls']['exportProps'][0]

    def test_epub_metadata_follows_english_document_language(self):
        m = self.epub_meta(lang='en')
        self.assertEqual((m['language'], m['author'], m['title']),
                         ('en', 'Apple Notes', 'Apple Notes Export'))

    def test_epub_metadata_follows_german_document_language(self):
        m = self.epub_meta(lang='de')
        self.assertEqual((m['language'], m['author'], m['title']),
                         ('de', 'Apple Notizen', 'Apple Notes Gesamtexport'))

    def test_epub_metadata_without_language_keeps_previous_default(self):
        self.assertEqual(self.epub_meta()['language'], 'de')

    def test_epub_metadata_unknown_language_falls_back_to_english(self):
        self.assertEqual(self.epub_meta(lang='xx')['language'], 'en')

    def test_one_format_failing_does_not_hide_the_others(self):
        res = self.harness('to_pages', self.scenario(exportThrows=['PDF']))
        got = dict(self.lines(res))
        self.assertTrue(got['pdf'].startswith('FEHLER'))
        self.assertNotIn('FEHLER', got['pages'])

    def test_existing_file_in_container_is_never_overwritten(self):
        box = os.path.join(self.tmp, 'box')
        victim = box + '/export-notes-stage-1-abcdef12.pdf'
        res = self.harness('to_pages', self.scenario(preexisting=[victim]))
        self.assertEqual(res['userFile'], 'USER FILE')
        self.assertEqual(res['calls']['export'], [])
        self.assertTrue([l for l in self.lines(res) if l[0] == 'pdf'][0][1].startswith('FEHLER'))

    def test_document_is_closed_when_save_throws(self):
        res = self.harness('to_pages', self.scenario(saveThrows=True))
        self.assertIsNotNone(res['threw'])
        self.assertEqual(len(res['calls']['close']), 1)
        self.assertEqual(res['calls']['close'][0], {'saving': 'no'})

    def test_close_failure_is_swallowed_after_results_exist(self):
        res = self.harness('to_pages', self.scenario(closeThrows=True))
        self.assertIsNone(res['threw'])

    def test_open_failure_propagates(self):
        res = self.harness('to_pages', self.scenario(openThrows=True))
        self.assertIn('could not open', res['threw'])
        self.assertEqual(res['calls']['close'], [])

    def test_stage_name_with_path_separator_is_rejected_before_pages_is_touched(self):  # scenario 15
        for bad in ('../evil', 'a/b', 'x\ny', ''):
            with self.subTest(bad=bad):
                res = self.harness('to_pages', self.scenario(stageBase=bad))
                self.assertIsNotNone(res['threw'])
                self.assertEqual(res['calls']['open'], 0)

    def test_waiting_is_bounded(self):
        res = self.harness('to_pages', self.scenario(saveMode='grow'))
        self.assertLess(res['clock'], 1500)            # virtual seconds: no endless wait


if __name__ == '__main__':
    unittest.main()
