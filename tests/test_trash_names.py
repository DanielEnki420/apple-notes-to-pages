"""Tests for lib/trash_names.py — detection of the Notes trash folder by name.

Notes.sdef offers no trash property or folder type, so the localized name is the
only available identifier; these tests use a synthetic localization table, never
the real Notes data."""
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import ROOT, PY  # noqa: E402

SCRIPT = os.path.join(ROOT, 'lib', 'trash_names.py')
TABLE = {'LocProvenance': {}, 'en': {'Recently Deleted': 'Recently Deleted'},
         'de': {'Recently Deleted': 'Zuletzt gelöscht'},
         'it': {'Recently Deleted': 'Eliminate'},
         'fr': {'Recently Deleted': 'Suppr. récentes'},
         'zh_CN': {'Recently Deleted': '最近删除'},
         'pt_BR': {'Recently Deleted': 'Apagadas'},
         'xx': {'Recently Deleted': 'Komma, Name'}}


class TestTrashNames(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='ent-trash-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.table = os.path.join(self.tmp, 'Localizable.loctable')
        with open(self.table, 'wb') as fh:
            plistlib.dump(TABLE, fh)

    def names(self, langs, table=None):
        env = dict(os.environ, EXPORT_NOTES_SYSLANGS=langs,
                   EXPORT_NOTES_LOCTABLE=table or self.table)
        out = subprocess.run([PY, SCRIPT], capture_output=True, text=True,
                             env=env, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip().split(',')

    def test_english_german_italian_are_always_covered(self):
        n = self.names('')
        for expected in ('Recently Deleted', 'Zuletzt gelöscht', 'Eliminate'):
            self.assertIn(expected, n)

    def test_system_languages_add_their_localized_name(self):
        n = self.names('fr-FR,zh-Hans-CN,pt-BR')
        for expected in ('Suppr. récentes', '最近删除', 'Apagadas'):
            self.assertIn(expected, n)

    def test_other_languages_are_not_added(self):
        self.assertNotIn('Suppr. récentes', self.names('de-DE'))

    def test_unknown_language_is_ignored(self):
        self.assertEqual(self.names('qq-QQ'), ['Recently Deleted', 'Zuletzt gelöscht', 'Eliminate'])

    def test_missing_or_corrupt_table_falls_back_to_fixed_names(self):
        fixed = ['Recently Deleted', 'Zuletzt gelöscht', 'Eliminate']
        self.assertEqual(self.names('fr-FR', table=os.path.join(self.tmp, 'nope')), fixed)
        bad = os.path.join(self.tmp, 'bad')
        with open(bad, 'w') as fh:
            fh.write('not a plist')
        self.assertEqual(self.names('fr-FR', table=bad), fixed)

    def test_names_with_a_comma_are_dropped(self):
        self.assertNotIn('Komma, Name', ','.join(self.names('xx')))
        self.assertTrue(all(',' not in x for x in self.names('xx')))

    def test_italian_name_matches_the_system_table_not_a_guess(self):
        # Checked against macOS NotesShared.framework: Italian is "Eliminate".
        self.assertIn('Eliminate', self.names(''))
        self.assertNotIn('Eliminati di recente', self.names(''))

    def test_real_system_table_if_present_yields_valid_names(self):
        real = '/System/Library/PrivateFrameworks/NotesShared.framework/Resources/Localizable.loctable'
        if not os.path.exists(real):
            self.skipTest('not macOS')
        env = dict(os.environ, EXPORT_NOTES_SYSLANGS='de-DE,it-IT,en-US')
        env.pop('EXPORT_NOTES_LOCTABLE', None)
        out = subprocess.run([PY, SCRIPT], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(out.returncode, 0)
        self.assertEqual(out.stdout.strip().split(','),
                         ['Recently Deleted', 'Zuletzt gelöscht', 'Eliminate'])


if __name__ == '__main__':
    unittest.main()
