"""Shared test helpers. Everything here is synthetic — no real notes are used.

Mock level: these helpers drive export-notes with a *fake* osascript
(tests/fakes/osascript). Tests built on them are mock-based integration
tests; they are NOT evidence of a working export with real Apple Notes/Pages.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAKES = os.path.join(ROOT, 'tests', 'fakes')
PY = sys.executable


def note(index, title, html, folder='Notes', locked=False, warning=None,
         created='2024-01-%02dT10:00:00.000Z', modified=None):
    """Manifest entry + html body for one synthetic note."""
    entry = {
        'index': index, 'id': 'x-coredata://synthetic/%d' % index,
        'title': title, 'folder': folder, 'account': 'Synthetic',
        'file': '%05d.html' % index, 'length': len(html), 'locked': locked,
        'created': created % (index + 1) if '%' in created else created,
        'modified': modified or '2024-02-01T10:00:00.000Z',
    }
    if warning:
        entry['warning'] = warning
    return entry, html


def make_fixture(directory, notes, errors=None, skipped=None, extra=None):
    """Write a manifest.json + notes/*.html as extract.js would."""
    os.makedirs(os.path.join(directory, 'notes'), exist_ok=True)
    entries = []
    for entry, html in notes:
        entries.append(entry)
        # The body always goes to a safe name; a tampered entry['file'] (used by
        # the traversal tests) only changes what the *manifest* claims.
        with open(os.path.join(directory, 'notes', '%05d.html' % entry['index']
                               if isinstance(entry['index'], int) else 'bad.html'),
                  'w', encoding='utf-8', errors='surrogatepass') as fh:
            fh.write(html)
    manifest = {'generated': '2024-02-01T00:00:00.000Z', 'notes': entries,
                'errors': errors or [], 'skipped': skipped or [],
                'total': len(entries)}
    if extra:
        manifest.update(extra)
    with open(os.path.join(directory, 'manifest.json'), 'w',
              encoding='utf-8') as fh:
        json.dump(manifest, fh)


class Sandbox(unittest.TestCase):
    """A throw-away copy of the project plus a fake HOME and fake osascript."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='ent-test-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.proj = os.path.join(self.tmp, 'proj')
        shutil.copytree(ROOT, self.proj, ignore=shutil.ignore_patterns(
            '.git', 'work', 'logs', '__pycache__', 'tests'))
        os.makedirs(os.path.join(self.proj, 'tests'))
        self.home = os.path.join(self.tmp, 'home')
        self.icloud = os.path.join(self.home, 'Library', 'Mobile Documents',
                                   'com~apple~CloudDocs')
        self.pages_box = os.path.join(self.home, 'Library', 'Mobile Documents',
                                      'com~apple~Pages', 'Documents')
        os.makedirs(self.icloud)
        self.fixture = os.path.join(self.tmp, 'fixture')
        self.call_log = os.path.join(self.tmp, 'calls.log')
        self.dest = os.path.join(self.icloud, 'Apple Notes Export')

    def env(self, **extra):
        e = dict(os.environ)
        e.update({
            'HOME': self.home,
            'PATH': FAKES + os.pathsep + e.get('PATH', ''),
            'EXPORT_NOTES_LANG': 'en',
            'FAKE_NOTES_FIXTURE': self.fixture,
            'FAKE_CALL_LOG': self.call_log,
        })
        e.update(extra)
        return e

    def run_export(self, *args, proj=None, timeout=120, **env):
        proc = subprocess.run(
            [os.path.join(proj or self.proj, 'export-notes')] + list(args),
            capture_output=True, text=True, env=self.env(**env),
            timeout=timeout)
        return proc

    def reports(self, proj=None):
        logs = os.path.join(proj or self.proj, 'logs')
        out = []
        if os.path.isdir(logs):
            for name in sorted(os.listdir(logs)):
                if name.endswith('.report.json'):
                    with open(os.path.join(logs, name), encoding='utf-8') as fh:
                        out.append(json.load(fh))
        return out

    def dest_files(self):
        if not os.path.isdir(self.dest):
            return []
        return sorted(os.listdir(self.dest))


def run_build(tmp, notes, order='tagebuch', **fixture_kw):
    """Run lib/build_docx.py on a synthetic fixture (unit level, no osascript).

    Returns (report_dict, docx_path)."""
    work = os.path.join(tmp, 'work')
    make_fixture(work, notes, **fixture_kw)
    out = os.path.join(tmp, 'out.docx')
    env = dict(os.environ, EXPORT_NOTES_LANG='en')
    proc = subprocess.run([PY, os.path.join(ROOT, 'lib', 'build_docx.py'),
                           work, out, order],
                          capture_output=True, text=True, env=env, timeout=120)
    if proc.returncode != 0:
        raise AssertionError('build_docx failed: %s' % proc.stderr[-500:])
    with open(os.path.join(work, 'report.json'), encoding='utf-8') as fh:
        return json.load(fh), out


def docx_xml(path, part='word/document.xml'):
    import zipfile
    with zipfile.ZipFile(path) as z:
        return z.read(part).decode('utf-8')


def tiny_png():
    """A valid 2x2 PNG, built with the standard library only."""
    import struct
    import zlib

    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    raw = b''.join(b'\x00' + b'\xff\x00\x00' * 2 for _ in range(2))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 2, 2, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
