#!/usr/bin/env python3
"""trash_names.py — Namen des Notes-Papierkorbs ("Recently Deleted") ermitteln.

Ausgabe: kommagetrennte Ordnernamen fuer extract.js (Argument skipFolders).

Warum Namen? Das Notes-Skriptverzeichnis (Notes.sdef) kennt an Ordner und Account
weder eine Papierkorb-Eigenschaft noch einen Ordnertyp; es gibt nur name, id,
shared und container. Die id ist eine undurchsichtige Core-Data-Kennung. Eine
sprachunabhaengige technische Kennung ist darueber also nicht erreichbar. Der
Name ist das einzige Merkmal, das Notes hergibt.

Damit der Name nicht von Hand gepflegt werden muss, wird er aus der
Lokalisierungstabelle von Notes selbst gelesen (NotesShared.framework,
Schluessel "Recently Deleted"):
  - die Namen der eingestellten Systemsprachen (AppleLanguages)
  - immer zusaetzlich Englisch, Deutsch und Italienisch
Ist die Tabelle nicht lesbar, gelten feste Namen fuer diese drei Sprachen.
Gelesen wird nur diese Systemdatei, kein Notes-Inhalt.

Grenze: dass der Ordner in Notes unter genau diesem Namen erscheint, ist aus der
Tabelle abgeleitet, nicht an einem echten Notes-Konto geprueft (siehe
docs/TESTING.md, Abschnitt "Manueller End-to-End-Test").
"""
import os
import plistlib
import subprocess
import sys

LOCTABLE = ('/System/Library/PrivateFrameworks/NotesShared.framework/'
            'Resources/Localizable.loctable')
KEY = 'Recently Deleted'
# Rueckfall und Mindestmenge: Englisch, Deutsch, Italienisch. Die Namen stammen
# aus der Tabelle oben (Italienisch lautet dort "Eliminate").
FEST = ['Recently Deleted', 'Zuletzt gelöscht', 'Eliminate']
IMMER = ('en', 'de', 'it')


def systemsprachen():
    """Sprachen aus EXPORT_NOTES_SYSLANGS (Tests) oder AppleLanguages."""
    roh = os.environ.get('EXPORT_NOTES_SYSLANGS')
    if roh is not None:
        return [s.strip() for s in roh.split(',') if s.strip()]
    try:
        out = subprocess.run(['defaults', 'read', '-g', 'AppleLanguages'],
                             capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [z.strip().strip('",()') for z in out.splitlines()
            if z.strip().strip('",()')]


def kandidaten(sprache):
    """'zh-Hans-CN' -> zh_CN, zh_Hans_CN, zh_Hans, zh; 'de-DE' -> de_DE, de."""
    teile = sprache.replace('_', '-').split('-')
    out = []
    if teile[0] == 'zh':
        if 'Hans' in teile:
            out.append('zh_CN')
        if 'Hant' in teile:
            out.append('zh_TW' if 'HK' not in teile else 'zh_HK')
    for n in range(len(teile), 0, -1):
        out.append('_'.join(teile[:n]))
    return out


def namen():
    gefunden = list(FEST)
    pfad = os.environ.get('EXPORT_NOTES_LOCTABLE', LOCTABLE)
    try:
        with open(pfad, 'rb') as fh:
            tabelle = plistlib.load(fh)
    except (OSError, ValueError, plistlib.InvalidFileException):
        return gefunden
    if not isinstance(tabelle, dict):
        return gefunden
    wunsch = list(IMMER)
    for s in systemsprachen():
        # genauester vorhandener Tabelleneintrag fuer diese Sprache
        wunsch.extend([c for c in kandidaten(s) if c in tabelle][:1])
    for sprache in wunsch:
        eintrag = tabelle.get(sprache)
        name = eintrag.get(KEY) if isinstance(eintrag, dict) else None
        if isinstance(name, str) and name and name not in gefunden:
            gefunden.append(name)
    return gefunden


def main():
    # Ein Komma oder Zeilenumbruch im Namen wuerde die Liste teilen.
    print(','.join(n for n in namen() if ',' not in n and '\n' not in n))
    return 0


if __name__ == '__main__':
    sys.exit(main())
