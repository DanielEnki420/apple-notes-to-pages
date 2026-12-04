"""Unit tests for lib/report.py: counters, status logic, schema validation, privacy."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import ROOT, PY, note, make_fixture  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, 'lib'))
import report as R  # noqa: E402

OK_DOCX = [{'format': 'docx', 'status': 'ok', 'file': 'Apple Notes Export.docx'}]


def res(index, status='complete', reasons=()):
    return {'index': index, 'status': status, 'reasons': list(reasons)}


def man(n, errors=0, skipped=None):
    return {'notes': [{'index': i, 'title': 'T%d' % i} for i in range(n)],
            'errors': [{'folder': 'F', 'stage': 'zugriff', 'message': 'x'}] * errors,
            'skipped': skipped or [], 'total': n}


def build(results, n=None, errors=0, skipped=None, outputs=OK_DOCX, requested=('docx',),
          mode='all', fatal='', images=0):
    n = len(results) if n is None else n
    rep = {'results': results, 'images': images}
    r = R.build_report(man(n, errors, skipped), rep, list(outputs), list(requested),
                       mode, fatal, 0)
    R.validate_report(r)
    return r


class TestStatusMatrix(unittest.TestCase):
    def test_all_complete_is_success(self):
        r = build([res(0), res(1)])
        self.assertEqual((r['status'], r['exported_complete'], r['notes_detected']), ('success', 2, 2))

    def test_failed_note_is_partial_failure(self):  # scenario 3
        r = build([res(0), res(1, 'failed', ['html_unreadable'])])
        self.assertEqual(r['status'], 'partial_failure')
        self.assertEqual((r['exported_complete'], r['failed']), (1, 1))

    def test_partial_note_is_never_success(self):
        r = build([res(0), res(1, 'partial', ['image_lost'])])
        self.assertEqual((r['status'], r['exported_partial']), ('partial_failure', 1))

    def test_read_errors_count_as_failed(self):
        r = build([res(0)], n=1, errors=2)
        self.assertEqual((r['status'], r['failed'], r['notes_detected']), ('partial_failure', 2, 3))

    def test_nothing_exported_is_failure(self):  # scenario 2
        r = build([res(0, 'failed', ['conversion_error'])])
        self.assertEqual(r['status'], 'failure')

    def test_locked_and_excluded_are_skipped_but_success(self):
        r = build([res(0), res(1, 'skipped', ['locked'])],
                  skipped=[{'folder': 'Recently Deleted', 'count': 4}])
        self.assertEqual((r['status'], r['skipped'], r['notes_detected']), ('success', 5, 6))
        codes = {w['code']: w['count'] for w in r['warnings']}
        self.assertEqual((codes['locked'], codes['excluded_folder']), (1, 4))

    def test_everything_skipped_is_failure_with_nothing_exported(self):
        r = build([res(0, 'skipped', ['locked'])], skipped=[{'folder': 'Recently Deleted', 'count': 2}])
        self.assertEqual((r['status'], r['skipped'], r['exported_complete']), ('failure', 3, 0))
        self.assertIn('nothing_exported', [e['code'] for e in r['errors']])

    def test_validator_rejects_success_without_any_exported_note(self):
        r = build([res(0)])
        r.update(exported_complete=0, skipped=1)
        with self.assertRaises(ValueError):
            R.validate_report(r)

    def test_requested_output_missing_downgrades_success(self):
        r = build([res(0)], outputs=[{'format': 'pages', 'status': 'ok', 'file': 'a.pages'},
                                     {'format': 'pdf', 'status': 'failed', 'error': 'output_failed'}],
                  requested=('pages', 'pdf'))
        self.assertEqual(r['status'], 'partial_failure')

    def test_requested_output_never_attempted_counts_as_missing(self):
        r = build([res(0)], outputs=[{'format': 'pages', 'status': 'ok', 'file': 'a.pages'}],
                  requested=('pages', 'epub'))
        self.assertEqual(r['status'], 'partial_failure')
        self.assertTrue(any(o['format'] == 'epub' and o['status'] == 'failed' for o in r['outputs']))

    def test_no_output_at_all_is_failure(self):
        r = build([res(0)], outputs=[], requested=('docx',))
        self.assertEqual(r['status'], 'failure')

    def test_pages_fallback_to_docx_is_partial_with_warning(self):
        r = build([res(0)], outputs=[{'format': 'pages', 'status': 'failed', 'error': 'output_failed'}]
                  + OK_DOCX, requested=('pages',))
        self.assertEqual(r['status'], 'partial_failure')
        self.assertIn('pages_fallback_docx', [w['code'] for w in r['warnings']])

    def test_zero_notes_is_failure_not_success(self):
        r = build([], n=0)
        self.assertEqual(r['status'], 'failure')
        self.assertIn('no_notes_found', [e['code'] for e in r['errors']])

    def test_fatal_code_forces_failure(self):
        r = R.build_report(None, None, [], ['pages'], 'all', 'notes_access_denied', 0)
        R.validate_report(r)
        self.assertEqual((r['status'], r['notes_detected']), ('failure', 0))
        self.assertEqual(r['errors'][0]['code'], 'notes_access_denied')

    def test_missing_build_report_means_nothing_exported(self):
        r = R.build_report(man(3), None, OK_DOCX, ['docx'], 'all', '', 0)
        R.validate_report(r)
        self.assertEqual((r['failed'], r['status']), (3, 'failure'))

    def test_test_mode_is_flagged(self):
        r = build([res(0)], mode='test')
        self.assertIn('test_mode_limited', [w['code'] for w in r['warnings']])


class TestValidation(unittest.TestCase):
    def good(self):
        return build([res(0), res(1, 'partial', ['image_lost'])])

    def test_sum_mismatch_is_rejected(self):  # scenario 17
        r = self.good()
        r['notes_detected'] += 1
        with self.assertRaises(ValueError):
            R.validate_report(r)

    def test_success_with_failures_is_rejected(self):
        r = build([res(0), res(1, 'failed', ['read_error'])])
        r['status'] = 'success'
        with self.assertRaises(ValueError):
            R.validate_report(r)

    def test_unknown_status_and_codes_are_rejected(self):
        for mutate in (lambda r: r.update(status='ok'),
                       lambda r: r['errors'].append({'code': 'made_up', 'count': 1}),
                       lambda r: r.update(title='leaked'),
                       lambda r: r.pop('failed'),
                       lambda r: r.update(failed=-1)):
            r = self.good()
            mutate(r)
            with self.assertRaises(ValueError):
                R.validate_report(r)

    def test_schema_file_matches_code_constants(self):
        with open(os.path.join(ROOT, 'docs', 'export-report.schema.json'), encoding='utf-8') as fh:
            schema = json.load(fh)
        props = schema['properties']
        self.assertEqual(tuple(props['status']['enum']), R.STATUS_VALUES)
        self.assertEqual(set(schema['required']), set(R.REQUIRED_KEYS))
        self.assertEqual(set(props), set(R.REQUIRED_KEYS))
        self.assertEqual(schema['properties']['schema_version']['const'], R.SCHEMA_VERSION)
        self.assertEqual(tuple(schema['$defs']['warning_code']['enum']), R.WARNING_CODES)
        self.assertEqual(tuple(schema['$defs']['error_code']['enum']), R.ERROR_CODES)
        self.assertEqual(tuple(schema['$defs']['reason_code']['enum']), R.REASON_CODES)


class TestCli(unittest.TestCase):
    """report.py as export-notes calls it: files in, JSON/log/exit code out."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='ent-rep-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.work = os.path.join(self.tmp, 'work')

    def run_cli(self, outputs_lines, notes, build_report, **kw):
        make_fixture(self.work, notes)
        with open(os.path.join(self.work, 'report.json'), 'w') as fh:
            json.dump(build_report, fh)
        outs = os.path.join(self.tmp, 'out.tsv')
        with open(outs, 'w') as fh:
            fh.write(outputs_lines)
        args = [PY, os.path.join(ROOT, 'lib', 'report.py'), '--work', self.work,
                '--requested', kw.get('requested', 'docx'), '--outputs', outs,
                '--json', os.path.join(self.tmp, 'r.json'),
                '--log', os.path.join(self.tmp, 'l.log'), '--lang', 'en']
        if kw.get('fatal'):
            args += ['--fatal', kw['fatal']]
        proc = subprocess.run(args, capture_output=True, text=True)
        with open(os.path.join(self.tmp, 'r.json')) as fh:
            data = json.load(fh)
        with open(os.path.join(self.tmp, 'l.log')) as fh:
            log = fh.read()
        return proc, data, log

    def test_exit_codes_mirror_status(self):
        n = [note(0, 'Geheimer Titel', '<div>x</div>')]
        proc, data, _ = self.run_cli('docx\tok\tApple Notes Export.docx\n', n,
                                     {'results': [res(0)], 'images': 0})
        self.assertEqual((proc.returncode, data['status']), (0, 'success'))
        proc, data, _ = self.run_cli('docx\tok\tApple Notes Export.docx\n', n,
                                     {'results': [res(0, 'partial', ['image_lost'])], 'images': 0})
        self.assertEqual((proc.returncode, data['status']), (3, 'partial_failure'))
        proc, data, _ = self.run_cli('', n, {'results': [res(0)], 'images': 0})
        self.assertEqual((proc.returncode, data['status']), (1, 'failure'))

    def test_no_titles_in_json_or_log_but_in_console(self):  # scenario 18
        n = [note(0, 'Streng Geheimer Titel', '<div>x</div>')]
        proc, data, log = self.run_cli('docx\tok\tApple Notes Export.docx\n', n,
                                       {'results': [res(0, 'partial', ['image_lost'])], 'images': 0})
        self.assertNotIn('Streng Geheimer Titel', json.dumps(data))
        self.assertNotIn('Streng Geheimer Titel', log)
        self.assertIn('Streng Geheimer Titel', proc.stdout)   # the user's own terminal
        self.assertIn('#0', log)

    def test_json_report_never_contains_paths(self):
        n = [note(0, 'T', '<div>x</div>')]
        _, data, _ = self.run_cli('docx\tok\t/Users/someone/iCloud/Apple Notes Export.docx\n', n,
                                  {'results': [res(0)], 'images': 0})
        self.assertEqual(data['outputs'][0]['file'], 'Apple Notes Export.docx')

    def test_fatal_code_via_cli(self):
        proc, data, _ = self.run_cli('', [], {'results': []}, fatal='target_not_writable')
        self.assertEqual((proc.returncode, data['status']), (1, 'failure'))
        self.assertIn('target_not_writable', [e['code'] for e in data['errors']])


if __name__ == '__main__':
    unittest.main()
