"""Tests for lib/safe_move.py — real filesystem operations in a temp dir."""
import errno
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import ROOT, PY  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, 'lib'))
import safe_move as SM  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='ent-mv-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dest = os.path.join(self.tmp, 'dest')
        os.makedirs(self.dest)

    def f(self, name, text='x'):
        p = os.path.join(self.tmp, name)
        with open(p, 'w') as fh:
            fh.write(text)
        return p

    def read(self, *parts):
        with open(os.path.join(self.dest, *parts)) as fh:
            return fh.read()


class TestNoOverwrite(Base):
    def test_free_name_is_used(self):
        out = SM.move_noreplace(self.f('a', 'new'), self.dest, 'Export', 'docx')
        self.assertEqual(os.path.basename(out), 'Export.docx')

    def test_existing_file_is_never_overwritten(self):  # scenario 12
        with open(os.path.join(self.dest, 'Export.docx'), 'w') as fh:
            fh.write('USER DATA')
        out = SM.move_noreplace(self.f('a', 'new'), self.dest, 'Export', 'docx')
        self.assertEqual(os.path.basename(out), 'Export (2).docx')
        self.assertEqual(self.read('Export.docx'), 'USER DATA')
        self.assertEqual(self.read('Export (2).docx'), 'new')

    def test_numbering_is_deterministic(self):  # scenario 5
        names = [os.path.basename(SM.move_noreplace(self.f('s%d' % i), self.dest, 'N', 'pdf'))
                 for i in range(4)]
        self.assertEqual(names, ['N.pdf', 'N (2).pdf', 'N (3).pdf', 'N (4).pdf'])

    def test_directory_package_is_not_nested_into_existing_package(self):
        existing = os.path.join(self.dest, 'Doc.pages')
        os.makedirs(existing)
        with open(os.path.join(existing, 'keep'), 'w') as fh:
            fh.write('keep')
        pkg = os.path.join(self.tmp, 'pkg.pages')
        os.makedirs(pkg)
        with open(os.path.join(pkg, 'new'), 'w') as fh:
            fh.write('new')
        out = SM.move_noreplace(pkg, self.dest, 'Doc', 'pages')
        self.assertEqual(os.path.basename(out), 'Doc (2).pages')
        self.assertEqual(os.listdir(existing), ['keep'])           # not nested into
        self.assertEqual(os.listdir(out), ['new'])

    def test_symlink_at_target_is_not_followed_or_replaced(self):
        victim = self.f('victim', 'precious')
        os.symlink(victim, os.path.join(self.dest, 'Export.docx'))
        out = SM.move_noreplace(self.f('a', 'new'), self.dest, 'Export', 'docx')
        self.assertEqual(os.path.basename(out), 'Export (2).docx')
        with open(victim) as fh:
            self.assertEqual(fh.read(), 'precious')

    def test_case_insensitive_collision_is_decided_by_filesystem(self):
        # APFS is usually case-insensitive; on a case-sensitive volume this is
        # simply two different names. Either way nothing is overwritten.
        with open(os.path.join(self.dest, 'EXPORT.docx'), 'w') as fh:
            fh.write('USER')
        SM.move_noreplace(self.f('a', 'new'), self.dest, 'Export', 'docx')
        self.assertEqual(self.read('EXPORT.docx'), 'USER')

    def test_unicode_names(self):  # scenario 7
        out = SM.move_noreplace(self.f('a'), self.dest, 'Übersicht 日本語 🎉', 'txt')
        self.assertTrue(os.path.exists(out))

    def test_source_is_gone_after_move(self):
        src = self.f('a')
        SM.move_noreplace(src, self.dest, 'E', 'txt')
        self.assertFalse(os.path.exists(src))


class TestFailureModes(Base):
    def test_missing_source(self):
        with self.assertRaises(FileNotFoundError):
            SM.move_noreplace(os.path.join(self.tmp, 'nope'), self.dest, 'E', 'txt')

    def test_invalid_target_directory(self):  # scenario 8
        with self.assertRaises(NotADirectoryError):
            SM.move_noreplace(self.f('a'), os.path.join(self.tmp, 'nodir'), 'E', 'txt')

    def test_unwritable_target_directory(self):  # scenario 9
        os.chmod(self.dest, 0o500)
        self.addCleanup(os.chmod, self.dest, 0o700)
        src = self.f('a', 'content')
        with self.assertRaises(OSError):
            SM.move_noreplace(src, self.dest, 'E', 'txt')
        self.assertTrue(os.path.exists(src))                      # nothing lost

    def test_unsupported_filesystem_aborts_instead_of_replacing(self):
        original = SM._rename_excl
        def deny(src, dst):
            raise OSError(errno.ENOTSUP, 'not supported')
        SM._rename_excl = deny
        self.addCleanup(setattr, SM, '_rename_excl', original)
        src = self.f('a', 'content')
        with open(os.path.join(self.dest, 'E.txt'), 'w') as fh:
            fh.write('USER')
        with self.assertRaises(OSError):
            SM.move_noreplace(src, self.dest, 'E', 'txt')
        self.assertEqual(self.read('E.txt'), 'USER')
        self.assertTrue(os.path.exists(src))

    def test_cross_volume_move_copies_exclusively_and_keeps_existing(self):
        real = SM._rename_excl
        calls = {'n': 0}
        def exdev_first(src, dst):
            if not os.path.basename(src).startswith('.export-notes-'):
                raise OSError(errno.EXDEV, 'cross-device')
            return real(src, dst)
        SM._rename_excl = exdev_first
        self.addCleanup(setattr, SM, '_rename_excl', real)
        with open(os.path.join(self.dest, 'E.txt'), 'w') as fh:
            fh.write('USER')
        out = SM.move_noreplace(self.f('a', 'new'), self.dest, 'E', 'txt')
        self.assertEqual(os.path.basename(out), 'E (2).txt')
        self.assertEqual(self.read('E.txt'), 'USER')
        self.assertEqual(sorted(os.listdir(self.dest)), ['E (2).txt', 'E.txt'])  # no temp left over
        del calls

    def test_cross_volume_failure_cleans_up_temp_and_keeps_source(self):
        real = SM._rename_excl
        def always_fail(src, dst):
            if os.path.basename(src).startswith('.export-notes-'):
                raise OSError(errno.EIO, 'io')
            raise OSError(errno.EXDEV, 'cross-device')
        SM._rename_excl = always_fail
        self.addCleanup(setattr, SM, '_rename_excl', real)
        src = self.f('a', 'content')
        with self.assertRaises(OSError):
            SM.move_noreplace(src, self.dest, 'E', 'txt')
        self.assertEqual(os.listdir(self.dest), [])
        self.assertTrue(os.path.exists(src))


class TestCli(Base):
    def run_cli(self, *args):
        return subprocess.run([PY, os.path.join(ROOT, 'lib', 'safe_move.py')] + list(args),
                              capture_output=True, text=True)

    def test_cli_prints_final_path(self):
        proc = self.run_cli(self.f('a'), self.dest, 'E', 'txt')
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), os.path.join(self.dest, 'E.txt'))

    def test_cli_rejects_path_separator_and_newline_in_names(self):  # scenario 15
        for bad in ('../x', 'a/b', 'a\nb'):
            with self.subTest(bad=bad):
                src = self.f('a')
                proc = self.run_cli(src, self.dest, bad, 'txt')
                self.assertEqual(proc.returncode, 2)
                self.assertTrue(os.path.exists(src))
        self.assertEqual(os.listdir(self.dest), [])

    def test_cli_failure_exit_code_without_leaking_paths(self):
        proc = self.run_cli(self.f('a'), os.path.join(self.tmp, 'missing'), 'E', 'txt')
        self.assertEqual(proc.returncode, 1)
        self.assertNotIn(self.tmp, proc.stderr)


if __name__ == '__main__':
    unittest.main()
