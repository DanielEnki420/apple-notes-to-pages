# Apple Notes → Pages

*[English version](README.md)*

Führt **alle** Apple-Notizen zu **einem** Pages-Dokument zusammen — mit
klickbarem Inhaltsverzeichnis, erhaltener Formatierung und Bildern.
Ein Befehl, wiederholbar, rein lesend.

![macOS](https://img.shields.io/badge/getestet%20auf-macOS%2026-lightgrey)
![Lizenz](https://img.shields.io/badge/Lizenz-MIT-blue)
![Abhängigkeiten](https://img.shields.io/badge/Abhängigkeiten-keine-brightgreen)

```bash
./export-notes
```

> Läuft ohne Installation: nur macOS-Bordmittel (AppleScript/JXA, `sips`) und
> die Python-Standardbibliothek. Kein `pip install`, kein Netzwerkzugriff,
> keine Fremddienste.

---

## Installation

```bash
git clone https://github.com/DanielEnki420/apple-notes-to-pages.git
cd apple-notes-to-pages
./export-notes --test
```

Kein Build, nichts zu installieren. Wer statt zu klonen ein ZIP herunterlädt,
macht das Script einmalig ausführbar: `chmod +x export-notes`.

**Voraussetzungen**

| | |
|---|---|
| macOS | mit Apple Notizen (immer vorhanden) |
| Pages | kostenlos im Mac App Store — ohne Pages entsteht ein DOCX |
| Python 3 | das mitgelieferte genügt (`/usr/bin/python3`) |

Python 3 kommt bei macOS mit den Command Line Tools. Fehlt es, bietet der erste
Aufruf die Installation an; auslösen lässt sie sich auch mit
`xcode-select --install`.

Pillow (PIL) ist **optional**. Ist es vorhanden, wird es zum Skalieren der
Bilder benutzt; andernfalls übernimmt `sips` diese Aufgabe — ein
macOS-Bordmittel, das Größen ermitteln, skalieren und Formate wandeln kann.
Beide Wege sind getestet.

**macOS-Berechtigungen.** Beim ersten Lauf fragt macOS einmalig, ob das Programm
Notizen und Pages steuern darf (Systemeinstellungen → Datenschutz & Sicherheit →
**Automation**, für die App, aus der du das Script startest, z. B. Terminal).
Beide Rückfragen bestätigen — ohne sie kann das Script keine Notizen lesen und
bricht mit klarer Meldung und Exit-Code 1 ab. Es versucht nie, diese Schutzmechanismen
zu umgehen. iCloud Drive muss aktiviert sein, weil das Ergebnis unter
`iCloud Drive/Apple Notes Export/` landet.

## Getestet mit

**Echter Ende-zu-Ende-Lauf** (Apple Notizen → Pages, echte Daten): vom Autor
entwickelt und geprüft auf **macOS 26.6 mit Pages 15.3** an einem einzelnen
iCloud-Konto mit rund 270 Notizen. Nur diese Kombination ist mit den echten
Programmen überprüft. Auf älteren macOS-Versionen sollte es laufen — die
verwendeten Schnittstellen (Skripting von Notizen und Pages, `sips`) gibt es seit
Jahren —, aber das ist ungeprüft; ebenso andere Kontotypen (Gmail, Exchange,
„Auf meinem Mac“), geteilte Notizen und sehr viel größere Bestände.

**Automatische Tests** (synthetische Notizen, *gemockte* Notizen/Pages) prüfen
Logik, Fehlerbehandlung, Sicherheitsprüfungen und Bericht. Sie liefen auf macOS
27.2.1 mit Python 3.15.2 und Node 22. Sie beweisen nicht, dass ein echter Export
auf einer bestimmten macOS-/Pages-Version funktioniert — was die Tests zeigen und
was nicht, steht in [docs/TESTING.md](docs/TESTING.md) samt manueller
Ende-zu-Ende-Checkliste.

Wer auf einem anderen System Probleme hat: Ein Issue mit macOS- und
Pages-Version hilft wirklich weiter.

## Benutzung

```bash
./export-notes            # vollständiger Export
./export-notes --test     # nur 3 Notizen, zum Ausprobieren
./export-notes --docx     # nur DOCX erzeugen, Pages-Schritt auslassen
./export-notes --status   # was hat sich seit dem letzten Export geändert?
./export-notes --cleanup  # löscht die Zwischendateien (siehe Sicherheit)
```

### Ausgabeformate

```bash
./export-notes --formats pages,pdf        # zusätzlich ein PDF
./export-notes --formats pages,pdf,epub   # PDF und E-Book
# möglich: pages, pdf, epub, word, text
```

Die Bildqualität in PDF und EPUB ist einstellbar. Bei rund 270 Notizen wird das
PDF mit `good` etwa 4,5 MB groß, mit `better` 7 MB und mit `best` 71 MB —
deshalb ist `good` die Voreinstellung.

```bash
./export-notes --formats pages,pdf --quality better
```

### Automatischer Export

```bash
./export-notes --schedule daily              # täglich um 20:00
./export-notes --schedule weekly          # sonntags um 20:00
./export-notes --schedule daily --at 03:30   # eigene Uhrzeit
./export-notes --schedule status                # zeigt, was eingerichtet ist
./export-notes --schedule off                   # schaltet ihn ab
```

Weitere Optionen werden übernommen, etwa `--schedule daily --formats pages,pdf`.
Der Zeitplan läuft über launchd, den macOS-Mechanismus für wiederkehrende Aufgaben.

Zwei Dinge dazu: Beim automatischen Lauf öffnet sich Pages kurz sichtbar — das
lässt sich nicht vermeiden, Pages exportiert nur im Vordergrund. Und beim ersten
Lauf fragt macOS einmalig nach der Erlaubnis, Notizen und Pages zu steuern;
diese Rückfrage muss bestätigt werden, sonst bricht der Export ab.

### Reihenfolge der Notizen

```bash
./export-notes --order diary     # älteste zuerst (Voreinstellung)
./export-notes --order reverse  # neueste zuerst
./export-notes --order modified    # zuletzt bearbeitete zuerst
./export-notes --order folder       # nach Ordner, wie in Apple Notizen
./export-notes --order title        # alphabetisch
```

`diary` sortiert nach dem **Erstellungsdatum**, nicht nach der letzten
Änderung — sonst rutschte eine alte Notiz nach vorn, sobald man sie einmal
anfasst. Bei den drei zeitlichen Reihenfolgen gliedert das Inhaltsverzeichnis
nach Jahren, bei `folder` nach Ordnernamen.

**Ergebnis:** `iCloud Drive/Apple Notes Export/Apple Notes Gesamtexport.pages`

`--status` sieht in Apple Notizen frisch nach und vergleicht mit dem letzten
Export — es liest dafür nur Titel und Datum, keine Inhalte, und ist deshalb in
etwa einer Sekunde fertig.

### Sprache

Die Ausgaben folgen deiner Systemsprache (Deutsch oder Englisch). Umstellen
lässt sich das mit `--lang de|en` oder der Umgebungsvariable
`EXPORT_NOTES_LANG`. Die deutschen Optionsnamen (`--reihenfolge`, `--formate`,
`--zeitplan`, `--bildqualitaet`, `--aufraeumen`, `--um`) funktionieren
unverändert als Zweitnamen weiter.

## Was im Dokument steht

- Titelseite, danach ein klickbares Inhaltsverzeichnis, nach Jahren gegliedert
  (bzw. nach Ordnern, siehe Reihenfolge)
- Pro Notiz: Titel als **Überschrift 1**, darunter Ordner und Datum, dann der Inhalt
- Jede Notiz beginnt auf einer neuen Seite
- Übernommen werden: fett, kursiv, unterstrichen, durchgestrichen, Aufzählungen,
  nummerierte Listen, Tabellen, Links, Bilder und Festbreitenschrift
  (Terminal-Ausgaben und Code bleiben als solche erkennbar)

Pages kann zusätzlich sein eigenes, automatisch gepflegtes Inhaltsverzeichnis
einblenden: **Ansicht → Inhaltsverzeichnis einblenden**. Das funktioniert, weil
alle Notiztitel echte Überschrift-1-Absätze sind.

## Exit-Codes und Exportbericht

Das Script meldet nur dann Erfolg, wenn alles Angeforderte erledigt ist.

| Exit-Code | Status im Bericht | Bedeutung |
|---|---|---|
| `0` | `success` | Jede exportierbare Notiz steht vollständig im Dokument, und jede angeforderte Ausgabe existiert. Passwortgeschützte Notizen und ausgeschlossene Ordner stehen **nicht** im Dokument: sie zählen als *übersprungen* — prüfe `skipped` im Bericht, `success` heißt nicht, dass `skipped` 0 ist |
| `3` | `partial_failure` | Das Dokument existiert, aber Notizen fehlen oder sind unvollständig (Bild verloren, Text nicht lesbar, Notiz nicht lesbar) oder eine angeforderte Ausgabe (z. B. PDF oder Pages selbst) fehlt |
| `1` | `failure` | Kein brauchbares Ergebnis: kein Zugriff auf Notizen, Ziel nicht beschreibbar, Aufbau fehlgeschlagen, abgebrochen, gar keine Notiz im Dokument (z. B. alles übersprungen: `nothing_exported`), … |
| `2` | – | Falsche Bedienung (unbekannte Option, ungültiger Wert) |

Jeder Lauf schreibt einen maschinenlesbaren Bericht nach
`logs/export_<Zeitstempel>.report.json` (Schema:
[docs/export-report.schema.json](docs/export-report.schema.json)). Beispiel und
Feldbeschreibung stehen in der [englischen README](README.md#exit-codes-and-the-export-report).
Immer gilt: `exported_complete + exported_partial + skipped + failed =
notes_detected`. Der Bericht enthält nur Zähler, Codes und Notiz-Indizes — keine
Titel, keinen Text, keine Pfade. Die Zusammenfassung in der Konsole zeigt die
Titel betroffener Notizen, damit du sie findest; das Protokoll enthält sie nicht.

## Sicherheit

- Es wird **ausschließlich lesend** auf Apple Notizen zugegriffen. Keine Notiz
  wird verändert, verschoben oder gelöscht.
- Vorhandene Dateien werden **nie überschrieben**. Das Ergebnis wird mit einer
  atomaren „scheitert, wenn es existiert“-Umbenennung abgelegt; existiert
  `Apple Notes Gesamtexport.pages`, entsteht `Apple Notes Gesamtexport (2).pages`
  und so weiter. Das gilt auch für die Zwischendateien im Pages-Ordner: sie
  tragen einen je Lauf eindeutigen Namen, und aufgeräumt werden ausschließlich
  genau diese Namen.
- Keine Netzwerkzugriffe, keine Fremddienste. Es wird nichts nachinstalliert.
  Bilder stammen nur aus der Notiz selbst (`data:`-Inhalt); externe
  Bildadressen und `file:`-Pfade werden nie geladen oder gelesen.
- Notiztext landet nie im AppleScript-/JXA-Code oder in Shell-Befehlen: Pfade
  und Optionswerte werden als Argumente übergeben und geprüft.
- Der Ordner „Zuletzt gelöscht“ bleibt bewusst außen vor. Die Skript-Schnittstelle
  von Notizen kennt weder eine Papierkorb-Eigenschaft noch einen Ordnertyp; der
  Ordner lässt sich daher nur **über den Namen** erkennen. `lib/trash_names.py`
  liest die lokalisierten Namen aus der Lokalisierungstabelle von Notizen selbst:
  Englisch, Deutsch (`Zuletzt gelöscht`) und Italienisch (`Eliminate`) immer,
  dazu deine Systemsprachen. Dass der Ordner in Notizen genau so heißt, ist aus
  dieser Tabelle abgeleitet und **an keinem echten Notizen-Konto geprüft**; ein
  Ordner mit anderem Namen wird exportiert, und ein normaler Ordner mit einem
  dieser Namen würde übersprungen und gezählt — prüfe `skipped` im Bericht.
- **Während des Exports liegen deine Notizinhalte im Klartext in `work/`** —
  lesbar nur für deinen Benutzer (Ordner `0700`, Dateien `0600`). Das Verzeichnis
  steht in `.gitignore` und darf nirgendwo eingecheckt werden. Liegt der
  Projektordner in einem synchronisierten Ordner, werden diese Kopien mit
  synchronisiert. `./export-notes --cleanup` entfernt sie; das fertige Dokument
  und die inhaltsfreien JSON-Berichte bleiben.
- Protokolle enthalten Zähler, Notiz-Indizes und Ordnernamen — nie Titel oder Text.
- Es läuft immer nur ein Export; ein zweiter Start wird abgelehnt, und
  `--cleanup` lehnt ab, solange ein Export läuft.

Bedrohungsmodell und Meldeweg für Schwachstellen: [SECURITY.md](SECURITY.md).

## Was exportiert wird — und was nicht

| Inhalt | Status |
|---|---|
| Einfacher und formatierter Text (fett, kursiv, unterstrichen, durchgestrichen, Festbreite) | exportiert |
| Überschriften, Aufzählungen/nummerierte Listen, Links (`http`, `https`, `mailto`, `tel`) | exportiert |
| Tabellen | exportiert (Verschachtelung und komplexe Layouts ungeprüft) |
| Bilder (PNG, JPEG, GIF, HEIC → JPEG) | exportiert; große auf 1400 px verkleinert |
| Leere Notizen | exportiert; mit Hinweis „kein darstellbarer Inhalt“ |
| Notizen mit gleichem Titel | alle exportiert; das Inhaltsverzeichnis ergänzt das Datum |
| Passwortgeschützte Notizen | **nicht exportiert** — Apple gibt den Inhalt nicht an die Automatisierung weiter. Titel samt sichtbarem Hinweis; zählt als *übersprungen* (`locked`) |
| Nicht lesbares / externes Bild | **nicht enthalten**, sichtbarer Platzhalter im Dokument, Notiz zählt als *teilweise* |
| Andere Anhänge (PDF, Scans, Audio, Zeichnungen) | **nicht enthalten**; Platzhalter im Dokument, Notiz zählt als *teilweise*. Die Erkennung vergleicht die von Notizen gemeldete Anhangzahl mit dem, was im Text ankommt; diese Heuristik ist an echten Daten ungeprüft |
| Verschachtelte Ordner | über die Ordnerliste des Kontos gelesen; ob Notizen dort verschachtelte Ordner liefert, ist **ungeprüft** |
| Notizen in „Zuletzt gelöscht“ | bewusst übersprungen (gezählt); Erkennung über den lokalisierten Ordnernamen, an echten Daten ungeprüft |
| Pages-Darstellung (Schriften, Abstände, Tabellenlayout) | bestimmt der DOCX-Import von Pages; nur in echtem Pages sichtbar — ein paar Notizen stichprobenartig prüfen |

## Bekannte Grenzen

**Passwortgeschützte Notizen.** Apple gibt den Inhalt gesperrter Notizen
grundsätzlich nicht an die Automatisierung weiter — unabhängig vom verwendeten
Werkzeug. Solche Notizen erscheinen im Dokument mit Titel und einem sichtbaren
Hinweis und zählen im Bericht als *übersprungen*. Wer den Inhalt braucht,
entsperrt die Notiz in Apple Notizen und exportiert erneut.

**Große Bilder** werden auf 1400 px längste Kante verkleinert, damit das
Dokument in Pages flüssig bleibt. Anpassbar über `MAX_PIXELS` in
`lib/build_docx.py`. Skaliert wird mit Pillow, falls vorhanden, sonst mit `sips`.

**HEIC-Fotos** (vom iPhone) werden über das macOS-Bordmittel `sips` nach JPEG
gewandelt, weil DOCX das Format nicht kennt.

**Die Pages-Umwandlung lässt sich von außen nicht prüfen.** Das Script prüft, ob
das DOCX wohlgeformt ist und ob Pages eine Datei erzeugt hat, die nicht mehr
wächst — nicht, was Pages mit jedem Absatz gemacht hat. Stichproben siehe unten.

**Zeitgesteuerte Läufe** öffnen Pages kurz sichtbar und brauchen die einmal
interaktiv erteilte Automation-Berechtigung.

## Wenn etwas klemmt

| Symptom | Was tun |
|---|---|
| `✗ Kein Zugriff auf Apple Notizen` (Exit 1) | Systemeinstellungen → Datenschutz & Sicherheit → Automation: dem Terminal die Steuerung von Notizen (und Pages) erlauben, dann erneut starten. |
| `Der Zielordner ist nicht beschreibbar` (Exit 1) | iCloud Drive abgemeldet/deaktiviert oder Ordner mit restriktiven Rechten. Beheben und erneut starten; es wurde nichts geschrieben. |
| `Pages hat nicht rechtzeitig geantwortet` (Exit 3) | Vermutlich wartet in Pages ein Dialog auf eine Eingabe (nach 30 Minuten wird der Schritt abgebrochen). Dialog schließen und erneut starten. Das DOCX wird ersatzweise abgelegt. |
| Exit 3, Bericht nennt `image_lost` / `attachment_unsupported` | Diese Inhalte fehlen im Dokument (Platzhalter zeigen die Stelle). Das Original steht in Apple Notizen. |
| `Es läuft bereits ein Export` | Abwarten; ist der Prozess weg, wird die verwaiste Sperre beim nächsten Start ersetzt. |
| Reste `export-notes-stage-…` im Pages-Ordner | Entstehen nur nach hartem Abbruch (Stromausfall, `kill -9`). Sie gehören zu einem früheren Lauf und dürfen von Hand gelöscht werden. |

**Fehlgeschlagenen Export gefahrlos wiederholen.** Einfach `./export-notes` erneut
aufrufen. Nichts wird überschrieben: das neue Ergebnis liegt neben dem früheren
als `Apple Notes Gesamtexport (2).pages`. Die unvollständige frühere Datei
löschst du selbst, wenn du sie nicht mehr brauchst. `--status` zeigt, was sich
seit dem letzten nicht fehlgeschlagenen Vollexport geändert hat.

## Tests

```bash
python3 -m unittest discover -s tests -t . -v   # gemockte Unit- und Integrationstests
python3 tests/mutation_check.py                 # erkennen die Tests absichtlich kaputten Code?
python3 tests/secret_scan.py --history          # Secret-Scan
```

Die Tests nutzen synthetische Notizen und ein vorgetäuschtes `osascript`; sie
berühren deine Apple Notizen nie. Einzelheiten, Testebenen und die manuelle
Ende-zu-Ende-Checkliste: [docs/TESTING.md](docs/TESTING.md).

## Wenn du das Ergebnis selbst überprüfen willst

Zwei Fallstricke, die leicht zu falschem Alarm führen:

**Der Textexport von Pages lässt Tabelleninhalte aus.** Wer ein exportiertes
Dokument über „Exportieren → Nur Text“ auf Vollständigkeit prüft, vermisst
alles, was in Tabellen steht. Für eine belastbare Prüfung stattdessen als PDF
exportieren.

**PDF-Text lässt sich nicht naiv auslesen.** Umlaute und die Ligaturen fl/fi/ff
kommen bei einfacher Extraktion verstümmelt an, und Kerning zerlegt Wörter in
Fragmente. Ein Abgleich auf Zeichenketten meldet dann Lücken, die keine sind.

## Aufbau

```
export-notes           Hauptscript, steuert den Ablauf
lib/extract.js         liest die Notizen (JXA, nur lesend) → HTML + manifest.json
lib/build_docx.py      baut daraus ein DOCX (nur Standardbibliothek + PIL)
lib/to_pages.js        lässt Pages das DOCX nativ als .pages sichern
lib/pruefe_docx.py     prüft das DOCX, bevor Pages es zu sehen bekommt
lib/report.py          Abgleich, Status und JSON-Bericht
lib/safe_move.py       Verschieben ohne je zu überschreiben
lib/diff_manifest.py   Vergleich mit dem letzten Export (--status)
lib/zeitplan.sh        richtet den launchd-Zeitplan ein und wieder ab
work/                  Zwischenstand und Manifest (darf gelöscht werden)
logs/                  je Lauf ein Protokoll und ein JSON-Bericht
tests/                 gemockte Tests, Fakes, Mutations- und Secret-Check
docs/                  Berichtsschema, Testanleitung
```

### Warum der Umweg über DOCX

Das `.pages`-Format ist proprietär; zuverlässig schreiben kann es nur Pages
selbst. DOCX ist der verlustärmste Weg dorthin: Überschriften, Seitenumbrüche,
Listen, Tabellen und eingebettete Bilder überträgt Pages beim Import sauber.
Den letzten Schritt erledigt Pages selbst per Automatisierung.

### Warum die Datei kurz im Pages-Ordner landet

Pages stammt aus dem App Store und läuft in einer Sandbox — es darf nicht in
einen beliebigen Ordner schreiben. Deshalb sichert es zuerst in seinen eigenen
iCloud-Ordner; das Script verschiebt die fertige Datei danach nach
„Apple Notes Export“.
