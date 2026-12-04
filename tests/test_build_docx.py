"""Unit tests for lib/build_docx.py (real code, synthetic notes, no Apple apps)."""
import base64
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import ROOT, PY, note, run_build, docx_xml, tiny_png  # noqa: E402

HAVE_SIPS = shutil.which('sips') is not None


class BuildCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='ent-build-')
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def build(self, notes, **kw):
        return run_build(self.tmp, notes, **kw)

    def status(self, report, index=0):
        return [r for r in report['results'] if r['index'] == index][0]


class TestContent(BuildCase):
    def test_plain_text_is_complete(self):  # scenario: successful export
        rep, out = self.build([note(0, 'Plain', '<div>Hallo Welt</div>')])
        self.assertEqual(self.status(rep)['status'], 'complete')
        self.assertIn('Hallo Welt', docx_xml(out))

    def test_empty_note_is_complete_not_failed(self):  # scenario 4
        rep, out = self.build([note(0, 'Leer', '')])
        self.assertEqual(self.status(rep)['status'], 'complete')
        self.assertEqual(len(rep['empty']), 1)
        self.assertIn('no displayable content', docx_xml(out))

    def test_unreadable_body_is_partial_not_complete(self):
        rep, out = self.build([note(0, 'X', '', warning='body read failed')])
        res = self.status(rep)
        self.assertEqual(res['status'], 'partial')
        self.assertIn('body_unreadable', res['reasons'])
        self.assertIn('could not be read', docx_xml(out))

    def test_locked_note_is_skipped_with_visible_marker(self):
        rep, out = self.build([note(0, 'Secret', '', locked=True)])
        res = self.status(rep)
        self.assertEqual((res['status'], res['reasons']), ('skipped', ['locked']))
        self.assertIn('password-protected', docx_xml(out))

    def test_headings_lists_tables_links(self):
        html = ('<div><h1>Titel</h1></div><ul><li>a</li><li>b</li></ul>'
                '<ol><li>eins</li></ol>'
                '<table><tr><td>c1</td><td>c2</td></tr></table>'
                '<div><a href="https://example.org/x">Link</a></div>')
        rep, out = self.build([note(0, 'Rich', html)])
        xml = docx_xml(out)
        self.assertEqual(self.status(rep)['status'], 'complete')
        for needle in ('Heading2', '<w:numPr>', '<w:tbl>', 'c2', '<w:hyperlink r:id='):
            self.assertIn(needle, xml)
        self.assertIn('https://example.org/x', docx_xml(out, 'word/_rels/document.xml.rels'))

    def test_unicode_and_international_text(self):  # scenario 7
        text = 'Ümläute äöüß · 日本語 · العربية · Ελληνικά · 🎉 emoji'
        rep, out = self.build([note(0, text, '<div>%s</div>' % text)])
        xml = docx_xml(out)
        self.assertEqual(self.status(rep)['status'], 'complete')
        for part in ('Ümläute', '日本語', 'العربية', 'Ελληνικά', '🎉'):
            self.assertIn(part, xml)

    def test_xml_illegal_characters_do_not_break_the_document(self):
        text = 'a￾b￿c\x00d\x0be\ud800f'
        rep, out = self.build([note(0, 'T', '<div>%s</div>' % text),
                               note(1, 'Other', '<div>fine</div>')])
        self.assertEqual(self.status(rep, 0)['status'], 'complete')
        self.assertEqual(self.status(rep, 1)['status'], 'complete')
        import xml.dom.minidom as md
        md.parseString(docx_xml(out).encode('utf-8'))   # must be well-formed

    def test_duplicate_titles_all_present(self):  # scenario 5 (titles in the document)
        rep, out = self.build([note(i, 'Neue Notiz', '<div>n%d</div>' % i) for i in range(3)])
        self.assertEqual(rep['ok'], 3)
        xml = docx_xml(out)
        for i in range(3):
            self.assertIn('n%d' % i, xml)
        self.assertEqual(len({r['index'] for r in rep['results']}), 3)

    def test_very_large_note(self):
        body = ''.join('<div>Zeile %d</div>' % i for i in range(20000))
        rep, out = self.build([note(0, 'Gross', body)])
        self.assertEqual(self.status(rep)['status'], 'complete')
        self.assertIn('Zeile 19999', docx_xml(out))


class TestAttachmentsAndImages(BuildCase):
    @unittest.skipUnless(HAVE_SIPS, 'sips (macOS) required for image handling')
    def test_valid_png_is_embedded(self):
        src = 'data:image/png;base64,' + base64.b64encode(tiny_png()).decode()
        rep, out = self.build([note(0, 'Img', '<div><img src="%s"></div>' % src)])
        self.assertEqual(self.status(rep)['status'], 'complete')
        self.assertEqual(rep['images'], 1)

    def test_external_image_is_partial_and_marked(self):  # scenario 13
        rep, out = self.build([note(0, 'I', '<div><img src="https://evil.example/t.png"></div>')])
        self.assertEqual(self.status(rep)['status'], 'partial')
        self.assertIn('Image not included', docx_xml(out))
        self.assertEqual(rep['images'], 0)

    def test_file_url_image_is_never_read(self):
        secret = os.path.join(self.tmp, 'secret.png')
        with open(secret, 'wb') as fh:
            fh.write(tiny_png())
        rep, out = self.build([note(0, 'I', '<div><img src="file://%s"></div>' % secret)])
        self.assertEqual(self.status(rep)['status'], 'partial')
        self.assertEqual(rep['images'], 0)

    def test_undeliverable_image_data_null(self):
        rep, _ = self.build([note(0, 'I', '<div><img src="data:(null);base64,(null)"></div>')])
        self.assertEqual(self.status(rep)['status'], 'partial')

    def test_garbage_image_bytes_are_reported_not_dropped(self):
        src = 'data:image/png;base64,' + base64.b64encode(b'not an image at all').decode()
        rep, out = self.build([note(0, 'I', '<div><img src="%s"></div>' % src)])
        self.assertEqual(self.status(rep)['status'], 'partial')
        self.assertIn('Image not included', docx_xml(out))

    def test_empty_base64_is_reported(self):
        rep, _ = self.build([note(0, 'I', '<div><img src="data:image/png;base64,"></div>')])
        self.assertEqual(self.status(rep)['status'], 'partial')

    def test_attachment_without_image_is_partial(self):
        rep, out = self.build([note(0, 'A', '<div><object data="x.pdf"></object></div>')])
        res = self.status(rep)
        self.assertEqual(res['status'], 'partial')
        self.assertIn('attachment_unsupported', res['reasons'])
        self.assertIn('Attachment not included', docx_xml(out))

    def test_object_wrapping_an_image_is_not_an_unsupported_attachment(self):
        src = 'data:image/png;base64,' + base64.b64encode(tiny_png()).decode()
        if not HAVE_SIPS:
            self.skipTest('sips required')
        rep, _ = self.build([note(0, 'A', '<div><object><img src="%s"></object></div>' % src)])
        self.assertEqual(self.status(rep)['status'], 'complete')

    def test_declared_but_missing_attachments_are_partial(self):
        e, h = note(0, 'A', '<div>text only</div>')
        e['attachments'] = 2
        rep, _ = self.build([(e, h)])
        res = self.status(rep)
        self.assertEqual((res['status'], res['reasons']), ('partial', ['attachment_unsupported']))

    def test_zero_declared_attachments_stay_complete(self):
        e, h = note(0, 'A', '<div>text only</div>')
        e['attachments'] = 0
        rep, _ = self.build([(e, h)])
        self.assertEqual(self.status(rep)['status'], 'complete')


class TestInjectionAndTraversal(BuildCase):
    def test_link_with_quote_does_not_break_xml_or_inject_attributes(self):  # scenario 14
        evil = 'https://e.com/"x" TargetMode="Internal" y="'
        rep, out = self.build([note(0, 'L', '<div><a href=\'%s\'>l</a></div>' % evil),
                               note(1, 'Fine', '<div>ok</div>')])
        rels = docx_xml(out, 'word/_rels/document.xml.rels')
        import xml.dom.minidom as md
        dom = md.parseString(rels.encode('utf-8'))
        for el in dom.getElementsByTagName('Relationship'):
            if el.getAttribute('Target').startswith('https://e.com'):
                self.assertEqual(el.getAttribute('TargetMode'), 'External')
                self.assertNotIn('"', el.getAttribute('Target'))
        self.assertEqual({r['status'] for r in rep['results']}, {'complete'})

    def test_dangerous_link_schemes_are_not_turned_into_links(self):
        for scheme in ('javascript:alert(1)', 'file:///etc/passwd', 'x-apple-reminder://1'):
            with self.subTest(scheme=scheme):
                tmp = tempfile.mkdtemp(prefix='ent-b2-')
                self.addCleanup(shutil.rmtree, tmp, True)
                _, out = run_build(tmp, [note(0, 'L', '<div><a href="%s">go</a></div>' % scheme)])
                self.assertNotIn(scheme.split(':')[0] + ':', docx_xml(out, 'word/_rels/document.xml.rels')
                                 .replace('http:', '').replace('https:', ''))

    def test_markup_in_text_is_escaped(self):  # AppleScript/shell metacharacters stay text
        payload = '"; do shell script "touch /tmp/pwned"; $(id) `id` <script>x</script>'
        rep, out = self.build([note(0, payload, '<div>%s</div>' % payload.replace('<', '&lt;'))])
        self.assertEqual(self.status(rep)['status'], 'complete')
        import xml.dom.minidom as md
        md.parseString(docx_xml(out).encode('utf-8'))

    def test_manifest_path_traversal_is_rejected(self):  # scenario 15
        secret = os.path.join(self.tmp, 'work', 'secret.html')
        e, h = note(0, 'T', '<div>x</div>')
        e['file'] = '../secret.html'
        os.makedirs(os.path.dirname(secret), exist_ok=True)
        with open(secret, 'w') as fh:
            fh.write('<div>TOPSECRET</div>')
        rep, out = self.build([(e, h)])
        self.assertEqual(self.status(rep)['status'], 'failed')
        self.assertIn('invalid_manifest_entry', self.status(rep)['reasons'])
        self.assertNotIn('TOPSECRET', docx_xml(out))

    def test_absolute_path_in_manifest_is_rejected(self):
        e, h = note(0, 'T', '<div>x</div>')
        e['file'] = '/etc/hosts'
        rep, _ = self.build([(e, h)])
        self.assertEqual(self.status(rep)['status'], 'failed')

    def test_non_integer_index_is_rejected_not_crashing(self):
        e, h = note(0, 'T', '<div>x</div>')
        e['index'] = '0; rm -rf /'
        rep, _ = self.build([(e, h), note(1, 'ok', '<div>y</div>')])
        self.assertEqual(sorted(r['status'] for r in rep['results']), ['complete', 'failed'])


class TestPruefe(unittest.TestCase):
    def test_validator_rejects_broken_package(self):
        tmp = tempfile.mkdtemp(prefix='ent-pr-')
        self.addCleanup(shutil.rmtree, tmp, True)
        bad = os.path.join(tmp, 'bad.docx')
        with open(bad, 'wb') as fh:
            fh.write(b'not a zip')
        proc = subprocess.run([PY, os.path.join(ROOT, 'lib', 'pruefe_docx.py'), bad],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)

    def test_validator_accepts_generated_package(self):
        tmp = tempfile.mkdtemp(prefix='ent-pr-')
        self.addCleanup(shutil.rmtree, tmp, True)
        _, out = run_build(tmp, [note(0, 'A', '<div>x</div>')])
        proc = subprocess.run([PY, os.path.join(ROOT, 'lib', 'pruefe_docx.py'), out],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout)


if __name__ == '__main__':
    unittest.main()
