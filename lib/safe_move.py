#!/usr/bin/env python3
"""safe_move.py — Datei oder Paket verschieben, ohne je etwas zu ueberschreiben.

Aufruf:  safe_move.py <quelle> <zielordner> <basisname> <endung>
Ausgabe: der Pfad, unter dem die Quelle tatsaechlich gelandet ist
         ("<basisname>.<endung>", sonst "<basisname> (2).<endung>" usw.)
Exit:    0 verschoben · 1 nicht verschoben (Meldung auf stderr, kein Inhalt)

Warum nicht `mv`? `mv` ueberschreibt eine vorhandene Datei, und es schiebt ein
Verzeichnis (ein .pages-Paket) in ein gleichnamiges vorhandenes Verzeichnis
hinein. Eine Pruefung "gibt es das schon?" vor dem Verschieben ist ausserdem
nicht atomar. Hier entscheidet allein das Dateisystem: macOS' renamex_np mit
RENAME_EXCL benennt um und schlaegt in einem einzigen Schritt fehl, wenn das
Ziel schon existiert — fuer Dateien wie fuer Verzeichnispakete.

Bei Dateisystemen ohne diese Unterstuetzung (ENOTSUP) wird bewusst NICHT auf
ein ueberschreibendes Verschieben zurueckgefallen, sondern abgebrochen.
"""
import ctypes
import errno
import os
import shutil
import sys

RENAME_EXCL = 0x00000004
MAX_VERSUCHE = 1000


def _rename_excl(src, dst):
    """Umbenennen, scheitert mit FileExistsError, wenn dst existiert."""
    if sys.platform == 'darwin':
        libc = ctypes.CDLL(None, use_errno=True)
        fn = libc.renamex_np
        fn.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        fn.restype = ctypes.c_int
        if fn(os.fsencode(src), os.fsencode(dst), RENAME_EXCL) != 0:
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err))
        return
    # Fallback ausserhalb von macOS (nur fuer Tests/Entwicklung): link() legt
    # das Ziel atomar und exklusiv an. Verzeichnisse lassen sich so nicht
    # verschieben — dann lieber abbrechen als ueberschreiben.
    if os.path.isdir(src) and not os.path.islink(src):
        raise OSError(errno.ENOTSUP, 'Verzeichnis ohne renamex_np nicht verschiebbar')
    os.link(src, dst)
    os.unlink(src)


def _kopie_exklusiv(src, dst):
    """Ueber Volumegrenzen: erst unter Hilfsnamen kopieren, dann exklusiv
    umbenennen. Schlaegt etwas fehl, wird nur der Hilfsname entfernt."""
    ordner = os.path.dirname(dst)
    tmp = os.path.join(ordner, '.export-notes-%d-%s.tmp'
                       % (os.getpid(), os.urandom(4).hex()))
    try:
        if os.path.isdir(src):
            shutil.copytree(src, tmp)
        else:
            shutil.copy2(src, tmp)
        _rename_excl(tmp, dst)
    except BaseException:
        if os.path.isdir(tmp) and not os.path.islink(tmp):
            shutil.rmtree(tmp, ignore_errors=True)
        elif os.path.lexists(tmp):
            os.unlink(tmp)
        raise
    # Erst nach erfolgreicher Kopie die Quelle entfernen.
    if os.path.isdir(src) and not os.path.islink(src):
        shutil.rmtree(src)
    else:
        os.unlink(src)


def move_noreplace(src, ziel_ordner, basis, endung, max_versuche=MAX_VERSUCHE):
    """Verschiebt src nach ziel_ordner und gibt den gewaehlten Pfad zurueck.
    Existiert der Name schon, wird "<basis> (n).<endung>" probiert."""
    if not os.path.lexists(src):
        raise FileNotFoundError(errno.ENOENT, 'Quelle fehlt')
    if not os.path.isdir(ziel_ordner):
        raise NotADirectoryError(errno.ENOTDIR, 'Zielordner fehlt')
    for i in range(1, max_versuche + 1):
        name = '%s.%s' % (basis, endung) if i == 1 \
            else '%s (%d).%s' % (basis, i, endung)
        ziel = os.path.join(ziel_ordner, name)
        try:
            _rename_excl(src, ziel)
            return ziel
        except FileExistsError:
            continue
        except OSError as e:
            if e.errno == errno.EEXIST:
                continue
            if e.errno == errno.EXDEV:
                try:
                    _kopie_exklusiv(src, ziel)
                    return ziel
                except FileExistsError:
                    continue
                except OSError as e2:
                    if e2.errno == errno.EEXIST:
                        continue
                    raise
            raise
    raise FileExistsError(errno.EEXIST, 'kein freier Name gefunden')


def main(argv):
    if len(argv) != 5:
        print('Aufruf: safe_move.py <quelle> <zielordner> <basisname> <endung>',
              file=sys.stderr)
        return 2
    quelle, ordner, basis, endung = argv[1:]
    # Namen duerfen kein Pfadtrenner und kein Zeilenumbruch sein.
    for teil in (basis, endung):
        if not teil or '/' in teil or '\n' in teil or '\x00' in teil:
            print('safe_move: ungueltiger Name', file=sys.stderr)
            return 2
    try:
        print(move_noreplace(quelle, ordner, basis, endung))
        return 0
    except OSError as e:
        # Nur der Fehlertext des Betriebssystems — keine Pfade mit Inhalt.
        print('safe_move: %s' % (e.strerror or e), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
