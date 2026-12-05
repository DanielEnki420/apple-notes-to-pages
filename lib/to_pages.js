#!/usr/bin/env osascript -l JavaScript
/*
 * to_pages.js — DOCX in Pages oeffnen, nativ sichern und weitere Formate ablegen.
 * Aufruf: osascript -l JavaScript to_pages.js <docx> <stage-name> <pages-container> [formate] [qualitaet] [sprache]
 *          stage-name = eindeutiger Arbeitsname dieses Laufs (ohne Endung). Alle
 *                       Dateien entstehen als <stage-name>.<endung> im Container;
 *                       eine vorhandene Datei wird nie ueberschrieben.
 *          formate = kommagetrennt aus: pages, pdf, epub, word, text
 *          qualitaet = Good | Better | Best (Bildqualitaet im PDF)
 *          sprache = de | en — Sprache des erzeugten Dokuments (Ueberschriften,
 *                    Inhaltsverzeichnis); bestimmt die EPUB-Metadaten.
 *                    Ohne Angabe: de (bisheriges Verhalten).
 *
 * Pages stammt aus dem App Store und laeuft in einer Sandbox: es darf nur
 * an wenige Orte schreiben, ein beliebiger Projektordner gehoert nicht dazu.
 * Deshalb wird immer zuerst in den eigenen iCloud-Container von Pages
 * gesichert (dort besteht immer Schreibrecht); das aufrufende Script
 * verschiebt die fertige Datei anschliessend an den Zielort.
 *
 * Ausgabe (stdout): je Zeile "<format><Tab><pfad>" oder "<format><Tab>FEHLER: ...".
 *
 * Pages wird ueber die Bundle-ID angesprochen, weil der sichtbare App-Name
 * je nach Version wechselt ("Pages" / "Pages Creator Studio").
 */
ObjC.import('Foundation');

// Von Pages unterstuetzte Ausgaben. "pages" laeuft ueber save (natives
// Format), alles andere ueber export.
// EPUB-Metadaten je Dokumentsprache. Der Titel entspricht dem Dateinamen,
// den export-notes waehlt (ZIEL_NAME).
var EPUB_META = {
  de: { title: 'Apple Notes Gesamtexport', author: 'Apple Notizen', language: 'de' },
  en: { title: 'Apple Notes Export',       author: 'Apple Notes',   language: 'en' }
};

var FORMATE = {
  pdf:  { endung: 'pdf',  name: 'PDF' },
  epub: { endung: 'epub', name: 'EPUB' },
  word: { endung: 'docx', name: 'Microsoft Word' },
  text: { endung: 'txt',  name: 'unformatted text' }
};

// Pages schreibt Exporte asynchron: der Aufruf kehrt zurueck, bevor die
// Datei fertig auf der Platte liegt. Deshalb aktiv warten, bis sie da ist
// und ihre Groesse sich nicht mehr aendert.
function warteAufDatei(fm, pfad, maxSekunden) {
  // Zwei Phasen, damit ein ausbleibender Export nicht minutenlang blockiert:
  // erst kurz auf das Erscheinen warten, dann geduldig auf das Fertigwerden.
  const ERSCHEINEN = 60;
  let da = false;
  for (let t = 0; t < ERSCHEINEN * 2 && !da; t++) {
    delay(0.5);
    da = fm.fileExistsAtPath($(pfad));
  }
  if (!da) return false;

  let letzte = -1, ruhig = 0;
  for (let t = 0; t < maxSekunden * 2; t++) {
    const attr = fm.attributesOfItemAtPathError($(pfad), $());
    const groesse = attr ? parseInt(attr.js.NSFileSize.js, 10) : 0;
    if (groesse > 0 && groesse === letzte) {
      ruhig++;
      if (ruhig >= 3) return true;      // 1,5 s unveraendert = fertig
    } else {
      ruhig = 0;
    }
    letzte = groesse;
    delay(0.5);
  }
  // Die Groesse hat sich bis zum Ablauf der Frist nicht beruhigt: die Datei
  // ist moeglicherweise unvollstaendig und darf nicht als fertig gelten.
  return false;
}

function run(argv) {
  const docxPath  = argv[0];
  const stageBase = argv[1];
  const container = argv[2];
  const formate   = (argv[3] || 'pages').split(',')
                      .map(function (f) { return f.trim().toLowerCase(); })
                      .filter(function (f) { return f.length; });
  const qualitaet = argv[4] || 'Good';
  const meta      = EPUB_META[argv[5] || 'de'] || EPUB_META.en;

  const fm = $.NSFileManager.defaultManager;
  if (!fm.fileExistsAtPath($(docxPath))) {
    throw new Error('Die Vorlage wurde nicht gefunden: ' + docxPath);
  }
  // Der Arbeitsname wird zu einem Dateinamen im Container: kein Pfadtrenner.
  if (!stageBase || /[\/\n\0]/.test(stageBase)) {
    throw new Error('Ungueltiger Arbeitsname');
  }
  fm.createDirectoryAtPathWithIntermediateDirectoriesAttributesError(
    $(container), true, $(), $());

  // Kollisionen mit fremden Dateien im Pages-Container ausschliessen: der
  // Arbeitsname ist je Lauf eindeutig, trotzdem wird nichts ueberschrieben.
  function frei(pfad) {
    if (fm.fileExistsAtPath($(pfad))) {
      throw new Error('Arbeitsdatei existiert bereits, wird nicht ueberschrieben');
    }
    return pfad;
  }

  const P = Application('com.apple.Pages');
  P.includeStandardAdditions = false;

  const ergebnisse = [];
  let doc = null;
  try {
    doc = P.open(Path(docxPath));
    delay(2);

    // Weitere Formate zuerst: danach wird das Dokument geschlossen.
    formate.forEach(function (f) {
      if (f === 'pages' || !FORMATE[f]) return;
      try {
        const ziel = frei(container + '/' + stageBase + '.' + FORMATE[f].endung);
        // Ohne Angabe exportiert Pages Bilder in voller Aufloesung — ein
        // PDF wird damit schnell mehrfach so gross wie noetig.
        const opt = {};
        if (f === 'pdf') {
          opt.imageQuality = qualitaet;
        } else if (f === 'epub') {
          opt.title = meta.title;
          opt.author = meta.author;
          opt.language = meta.language;
          opt.imageQuality = qualitaet;
        }
        P.export(doc, { to: Path(ziel), as: FORMATE[f].name,
                        withProperties: opt });
        if (warteAufDatei(fm, ziel, 600)) ergebnisse.push(f + '\t' + ziel);
        else ergebnisse.push(f + '\tFEHLER: Datei erschien nicht oder wurde nicht fertig');
      } catch (e) {
        ergebnisse.push(f + '\tFEHLER: ' + e.message);
      }
    });

    if (formate.indexOf('pages') !== -1) {
      const stage = frei(container + '/' + stageBase + '.pages');
      P.save(doc, { in: Path(stage), as: 'Pages Format' });
      // Pages haengt beim nativen Sichern die Endung des UTI an
      // (com.apple.iwork.pages.pages-tef).
      const kandidaten = [stage + '.pages-tef', stage, stage + '.pages'];
      let gefunden = null;
      // kurz warten, bis Pages ueberhaupt etwas angelegt hat
      for (let t = 0; t < 120 && !kandidaten.some(function (k) {
             return fm.fileExistsAtPath($(k)); }); t++) { delay(0.5); }
      for (let k = 0; k < kandidaten.length && !gefunden; k++) {
        if (fm.fileExistsAtPath($(kandidaten[k]))
            && warteAufDatei(fm, kandidaten[k], 600)) gefunden = kandidaten[k];
      }
      if (gefunden) ergebnisse.unshift('pages\t' + gefunden);
      else ergebnisse.unshift('pages\tFEHLER: Pages meldete Erfolg, es wurde aber keine fertige Datei gefunden');
    }
  } finally {
    // Das Dokument wird auch bei einem Fehler geschlossen, ungesichert.
    try { if (doc) doc.close({ saving: 'no' }); } catch (e) {}
  }
  return ergebnisse.join('\n');
}
