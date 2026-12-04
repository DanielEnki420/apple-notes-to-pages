#!/usr/bin/env python3
"""report.py — Abgleich und maschinenlesbarer Exportbericht.

Aufruf (durch export-notes):
  report.py --work DIR --mode all|test --requested pages,pdf --outputs FILE
            --json PFAD [--log PFAD] [--started-ms N] [--fatal CODE] [--lang de|en]

Erzeugt
  * eine lesbare Zusammenfassung auf stdout (mit Notiztiteln, nur fuer die
    Konsole des Benutzers),
  * dieselbe Zusammenfassung OHNE Titel im Protokoll (--log),
  * den JSON-Bericht (--json): nur Zaehler, Statuswerte, Fehlercodes und
    Notiz-Indizes — keine Titel, keine Inhalte, keine Pfade ausser dem
    Dateinamen des Ergebnisses.

Exit-Code (spiegelt den Status): 0 success · 3 partial_failure · 1 failure.

Ergebniskategorien je Notiz (ihre Summe ist immer notes_detected):
  complete  Notiz vollstaendig im Dokument
  partial   im Dokument, aber mit Verlust (Bild, Anhang, Text nicht lesbar)
  skipped   bewusst nicht exportiert (gesperrt, ausgeschlossener Ordner)
  failed    nicht im Dokument
"""
import argparse
import json
import os
import sys
import time

SCHEMA_VERSION = '1.0'
STATUS_VALUES = ('success', 'partial_failure', 'failure')
EXIT_CODES = {'success': 0, 'partial_failure': 3, 'failure': 1}
NOTE_STATUS = ('complete', 'partial', 'skipped', 'failed')
OUTPUT_STATUS = ('ok', 'failed')
FORMAT_VALUES = ('pages', 'pdf', 'epub', 'word', 'text', 'docx')

# Alle Codes, die im Bericht vorkommen duerfen (wird beim Validieren geprueft).
WARNING_CODES = (
    'locked', 'excluded_folder', 'image_lost', 'attachment_unsupported',
    'body_unreadable', 'test_mode_limited', 'pages_fallback_docx',
)
ERROR_CODES = (
    'read_error', 'html_unreadable', 'conversion_error',
    'invalid_manifest_entry', 'not_exported', 'no_notes_found', 'nothing_exported',
    'output_failed', 'internal_inconsistency',
    # fatale Ursachen (von export-notes gesetzt)
    'notes_access_denied', 'notes_read_failed', 'manifest_unreadable',
    'build_failed', 'docx_invalid', 'target_not_writable',
    'icloud_unavailable', 'python_missing', 'disk_space', 'lock_held',
    'aborted', 'unexpected',
)
REASON_CODES = ('locked', 'excluded_folder', 'image_lost',
                'attachment_unsupported', 'body_unreadable', 'html_unreadable',
                'conversion_error', 'invalid_manifest_entry', 'read_error',
                'not_exported')
REQUIRED_KEYS = ('schema_version', 'status', 'mode', 'notes_detected',
                 'exported_complete', 'exported_partial', 'skipped', 'failed',
                 'images_included', 'duration_ms', 'outputs', 'warnings',
                 'errors', 'incomplete_notes', 'generated_at')


def load_json(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return None


# ------------------------------------------------------------ Berechnung ----

def build_report(man, rep, outputs, requested, mode, fatal, started_ms):
    """Bericht aus Manifest (extract.js), Bauergebnis (build_docx.py) und den
    Ausgabeergebnissen (export-notes) berechnen. Reine Funktion — gut testbar."""
    warnings, errors, incomplete = {}, {}, []

    def add(bucket, code, n=1):
        if n > 0:
            bucket[code] = bucket.get(code, 0) + n

    notes = (man or {}).get('notes', [])
    read_errors = (man or {}).get('errors', [])
    skipped_folders = (man or {}).get('skipped', [])
    results = (rep or {}).get('results')

    counts = {'complete': 0, 'partial': 0, 'skipped': 0, 'failed': 0}

    if man is not None and results is None:
        # Manifest da, aber das Dokument wurde nie gebaut: nichts ist exportiert.
        for n in notes:
            counts['failed'] += 1
            add(errors, 'not_exported')
            incomplete.append({'index': n.get('index'), 'status': 'failed',
                               'reasons': ['not_exported']})
    else:
        for r in (results or []):
            st = r.get('status')
            if st not in counts:
                st = 'failed'
                r = dict(r, reasons=list(r.get('reasons', [])) + ['not_exported'])
            counts[st] += 1
            for reason in r.get('reasons', []):
                add(errors if st == 'failed' else warnings, reason)
            if st != 'complete':
                incomplete.append({'index': r.get('index'), 'status': st,
                                   'reasons': list(r.get('reasons', []))})
        # Manifest-Eintraege ohne Ergebnis (Aufbau unvollstaendig) zaehlen als
        # nicht exportiert, damit die Summe stimmt.
        fehlend = len(notes) - len(results or [])
        if results is not None and fehlend > 0:
            counts['failed'] += fehlend
            add(errors, 'not_exported', fehlend)

    # Notizen, die gar nicht erst gelesen werden konnten
    counts['failed'] += len(read_errors)
    add(errors, 'read_error', len(read_errors))

    # Notizen in bewusst ausgeschlossenen Ordnern
    ausgelassen = sum(int(s.get('count') or 0) for s in skipped_folders)
    counts['skipped'] += ausgelassen
    add(warnings, 'excluded_folder', ausgelassen)

    detected = sum(counts.values())
    if mode == 'test':
        add(warnings, 'test_mode_limited')

    out_list = []
    for o in outputs:
        entry = {'format': o['format'], 'status': o['status']}
        if o.get('file'):
            entry['file'] = o['file']
        if o['status'] == 'failed':
            entry['error'] = o.get('error') or 'output_failed'
        out_list.append(entry)
    ok_formats = {o['format'] for o in out_list if o['status'] == 'ok'}
    missing = [f for f in requested if f not in ok_formats]
    for f in missing:
        if not any(o['format'] == f for o in out_list):
            out_list.append({'format': f, 'status': 'failed', 'error': 'output_failed'})
    for o in out_list:
        if o['status'] == 'failed':
            add(errors, 'output_failed')
    if any(o['format'] == 'docx' and o['status'] == 'ok' for o in out_list) \
            and 'pages' in requested:
        add(warnings, 'pages_fallback_docx')

    if fatal:
        add(errors, fatal if fatal in ERROR_CODES else 'unexpected')
    if detected == 0 and not fatal:
        add(errors, 'no_notes_found')
    # Alles uebersprungen (nur gesperrte Notizen / nur ausgeschlossene Ordner):
    # es ist keine einzige Notiz im Dokument. Das ist kein Erfolg.
    if detected > 0 and counts['complete'] + counts['partial'] == 0 \
            and not counts['failed'] and not fatal:
        add(errors, 'nothing_exported')

    # ---- Gesamtstatus ----
    if fatal or not ok_formats or counts['complete'] + counts['partial'] == 0:
        status = 'failure'
    elif counts['failed'] or counts['partial'] or missing:
        status = 'partial_failure'
    else:
        status = 'success'

    return {
        'schema_version': SCHEMA_VERSION,
        'status': status,
        'mode': mode,
        'notes_detected': detected,
        'exported_complete': counts['complete'],
        'exported_partial': counts['partial'],
        'skipped': counts['skipped'],
        'failed': counts['failed'],
        'images_included': int((rep or {}).get('images', 0)),
        'duration_ms': max(0, int(time.time() * 1000) - int(started_ms or 0))
                       if started_ms else 0,
        'outputs': out_list,
        'warnings': [{'code': c, 'count': n} for c, n in sorted(warnings.items())],
        'errors': [{'code': c, 'count': n} for c, n in sorted(errors.items())],
        'incomplete_notes': incomplete,
        'generated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    }


def validate_report(r):
    """Konsistenz und Form pruefen; wirft ValueError. Quelle der Wahrheit fuer
    docs/export-report.schema.json."""
    def fail(msg):
        raise ValueError(msg)

    if not isinstance(r, dict):
        fail('Bericht ist kein Objekt')
    for k in REQUIRED_KEYS:
        if k not in r:
            fail('Feld fehlt: %s' % k)
    if r['schema_version'] != SCHEMA_VERSION:
        fail('schema_version')
    if r['status'] not in STATUS_VALUES:
        fail('status')
    if r['mode'] not in ('all', 'test'):
        fail('mode')
    for k in ('notes_detected', 'exported_complete', 'exported_partial',
              'skipped', 'failed', 'images_included', 'duration_ms'):
        if not isinstance(r[k], int) or isinstance(r[k], bool) or r[k] < 0:
            fail('Zaehler ungueltig: %s' % k)
    summe = r['exported_complete'] + r['exported_partial'] + r['skipped'] + r['failed']
    if summe != r['notes_detected']:
        fail('Summe der Kategorien (%d) != notes_detected (%d)'
             % (summe, r['notes_detected']))
    for o in r['outputs']:
        if o.get('format') not in FORMAT_VALUES or o.get('status') not in OUTPUT_STATUS:
            fail('outputs ungueltig')
    for key, erlaubt in (('warnings', WARNING_CODES), ('errors', ERROR_CODES)):
        for e in r[key]:
            if e.get('code') not in erlaubt or not isinstance(e.get('count'), int):
                fail('%s ungueltig: %r' % (key, e.get('code')))
    for n in r['incomplete_notes']:
        if n.get('status') not in NOTE_STATUS or n['status'] == 'complete':
            fail('incomplete_notes ungueltig')
        if any(c not in REASON_CODES for c in n.get('reasons', [])):
            fail('incomplete_notes: unbekannter Grund')
    nicht_ok = [o for o in r['outputs'] if o['status'] != 'ok']
    if r['status'] == 'success':
        if r['failed'] or r['exported_partial'] or nicht_ok or r['errors']:
            fail('status success trotz Fehlern/Teilexporten')
    if r['status'] != 'failure' and r['exported_complete'] + r['exported_partial'] == 0:
        fail('status ohne exportierte Notiz muss failure sein')
    # Kein Freitext: der Bericht darf keine unbekannten Felder tragen.
    erlaubt_keys = set(REQUIRED_KEYS)
    extra = set(r) - erlaubt_keys
    if extra:
        fail('unbekannte Felder: %s' % ', '.join(sorted(extra)))
    return True


def write_json(path, report):
    tmp = '%s.tmp.%d' % (path, os.getpid())
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
        fh.write('\n')
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


# ----------------------------------------------------------------- Ausgabe ----

def render(report, titles, lang, redact, size_text=None):
    DE = lang == 'de'

    def t(de, en):
        return de if DE else en

    L = []
    p = L.append
    p(t('  Notizen gefunden:         %d', '  Notes found:              %d') % report['notes_detected'])
    p(t('  vollstaendig exportiert:  %d', '  exported completely:      %d') % report['exported_complete'])
    p(t('  teilweise exportiert:     %d', '  exported partially:       %d') % report['exported_partial'])
    wcount = {w['code']: w['count'] for w in report['warnings']}
    extra = []
    if wcount.get('locked'):
        extra.append(t('gesperrt: %d', 'locked: %d') % wcount['locked'])
    if wcount.get('excluded_folder'):
        extra.append(t('ausgeschlossene Ordner: %d', 'excluded folders: %d') % wcount['excluded_folder'])
    p(t('  uebersprungen:            %d', '  skipped:                  %d') % report['skipped']
      + ('  (%s)' % ', '.join(extra) if extra else ''))
    p(t('  fehlgeschlagen:           %d', '  failed:                   %d') % report['failed'])
    p(t('  Bilder uebernommen:       %d', '  images included:          %d') % report['images_included'])

    labels = {
        'locked': t('passwortgeschuetzt, Inhalt von Apple gesperrt', 'password-protected, content locked by Apple'),
        'image_lost': t('Bild nicht uebernommen', 'image not included'),
        'attachment_unsupported': t('Anhang nicht uebernommen', 'attachment not included'),
        'body_unreadable': t('Text nicht lesbar', 'text not readable'),
        'html_unreadable': t('Datei nicht lesbar', 'file not readable'),
        'conversion_error': t('Umwandlung fehlgeschlagen', 'conversion failed'),
        'invalid_manifest_entry': t('ungueltiger Eintrag', 'invalid entry'),
        'not_exported': t('nicht exportiert', 'not exported'),
    }
    for n in report['incomplete_notes']:
        why = ', '.join(labels.get(c, c) for c in n['reasons'])
        mark = {'partial': '~', 'failed': '!', 'skipped': '-'}[n['status']]
        if redact:
            name = '#%s' % n['index']
        else:
            name = (titles.get(n['index']) or '#%s' % n['index'])[:70]
        p('    %s %s — %s' % (mark, name, why))
    for e in report['errors']:
        if e['code'] == 'read_error':
            p(t('    ! %d Notiz(en) nicht lesbar', '    ! %d note(s) unreadable') % e['count'])
    for o in report['outputs']:
        if o['status'] == 'ok':
            p('    ✓ %s: %s' % (o['format'], o.get('file', '')))
        else:
            p('    ✗ %s: %s' % (o['format'], o.get('error', 'output_failed')))
    if size_text:
        p(size_text)

    st = report['status']
    if st == 'success':
        if report['skipped']:
            p(t('  → NICHT vollstaendig: %d Notiz(en) bewusst uebersprungen und NICHT im '
                'Dokument (siehe "uebersprungen" oben); alle uebrigen sind enthalten.',
                '  → NOT complete: %d note(s) deliberately skipped and NOT in the '
                'document (see "skipped" above); all others are included.')
              % report['skipped'])
        else:
            p(t('  → Vollstaendig: jede gefundene Notiz ist im Dokument enthalten.',
                '  → Complete: every note found is present in the document.'))
    elif st == 'partial_failure':
        p(t('  → UNVOLLSTAENDIG: %d Notiz(en) fehlen oder sind nur teilweise enthalten, '
            '%d angeforderte Ausgabe(n) fehlen (siehe oben).',
            '  → INCOMPLETE: %d note(s) are missing or only partly included, '
            '%d requested output(s) missing (see above).')
          % (report['failed'] + report['exported_partial'],
             len([o for o in report['outputs'] if o['status'] != 'ok'])))
    else:
        p(t('  → FEHLGESCHLAGEN: kein brauchbares Ergebnis (Fehler: %s).',
            '  → FAILED: no usable result (errors: %s).')
          % (', '.join(e['code'] for e in report['errors']) or '-'))
    p(t('  Status: %s (Exit-Code %d)', '  Status: %s (exit code %d)') % (st, EXIT_CODES[st]))
    return '\n'.join(L)


def read_outputs(path):
    """Zeilen: <format>\\t<ok|failed>\\t<dateiname|fehlercode>"""
    out = []
    try:
        with open(path, encoding='utf-8') as fh:
            for line in fh:
                parts = line.rstrip('\n').split('\t')
                if len(parts) < 2 or parts[1] not in OUTPUT_STATUS:
                    continue
                o = {'format': parts[0], 'status': parts[1]}
                detail = parts[2] if len(parts) > 2 else ''
                if parts[1] == 'ok':
                    o['file'] = os.path.basename(detail)
                else:
                    o['error'] = detail if detail else 'output_failed'
                out.append(o)
    except OSError:
        pass
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--work', required=True)
    ap.add_argument('--mode', default='all', choices=('all', 'test'))
    ap.add_argument('--requested', default='')
    ap.add_argument('--outputs', default='')
    ap.add_argument('--json', required=True)
    ap.add_argument('--log', default='')
    ap.add_argument('--started-ms', type=int, default=0)
    ap.add_argument('--fatal', default='')
    ap.add_argument('--result', default='')
    ap.add_argument('--lang', default=os.environ.get('EXPORT_NOTES_LANG', 'de'))
    a = ap.parse_args(argv)

    man = load_json(os.path.join(a.work, 'manifest.json'))
    rep = load_json(os.path.join(a.work, 'report.json'))
    outputs = read_outputs(a.outputs) if a.outputs else []
    requested = [f for f in a.requested.split(',') if f]

    report = build_report(man, rep, outputs, requested, a.mode, a.fatal, a.started_ms)
    try:
        validate_report(report)
    except ValueError as e:
        # Ein widerspruechlicher Bericht darf nie als Erfolg durchgehen.
        report = build_report(man, rep, outputs, requested, a.mode,
                              'unexpected', a.started_ms)
        report['errors'].append({'code': 'internal_inconsistency', 'count': 1})
        report['status'] = 'failure'
        print('  ✗ Interner Konsistenzfehler im Bericht: %s' % e, file=sys.stderr)

    titles = {n.get('index'): (n.get('title') or '')
              for n in (man or {}).get('notes', [])}
    size_text = None
    if a.result and os.path.exists(a.result):
        size = 0
        if os.path.isdir(a.result):
            for root, _, files in os.walk(a.result):
                size += sum(os.path.getsize(os.path.join(root, f)) for f in files)
        else:
            size = os.path.getsize(a.result)
        size_text = ('  Dateigroesse:             %.1f MB' if a.lang == 'de'
                     else '  file size:                %.1f MB') % (size / 1048576)

    try:
        write_json(a.json, report)
    except OSError as e:
        print('  ✗ Bericht konnte nicht geschrieben werden: %s' % e.strerror,
              file=sys.stderr)
        if report['status'] == 'success':
            report['status'] = 'failure'

    print(render(report, titles, a.lang, redact=False, size_text=size_text))
    if a.log:
        try:
            with open(a.log, 'a', encoding='utf-8') as fh:
                fh.write(render(report, titles, a.lang, redact=True,
                                size_text=size_text) + '\n')
        except OSError:
            pass
    return EXIT_CODES[report['status']]


if __name__ == '__main__':
    sys.exit(main())
