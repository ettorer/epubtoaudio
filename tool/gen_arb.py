#!/usr/bin/env python3
"""Source of truth for UI strings: regenerates lib/l10n/app_it.arb (template) and app_en.arb.
Edit this table (or the ARB files directly) and run `flutter gen-l10n`."""
import json
from pathlib import Path

S, I = "String", "int"
# key: (italiano, english, {placeholder: type}, description)
T = {
 "appTitle": ("EPUB → Audiolibro MP3", "EPUB → MP3 Audiobook", {}, "Window/app bar title"),
 "uiLanguage": ("Lingua interfaccia", "Interface language", {}, "Tooltip of the UI language dropdown"),
 "tooltipWorkerLog": ("Log del worker", "Worker log", {}, ""),
 "tooltipSettings": ("Impostazioni", "Settings", {}, ""),
 "actionCancel": ("Annulla", "Cancel", {}, ""),
 "actionClose": ("Chiudi", "Close", {}, ""),
 "actionLog": ("Log", "Log", {}, "Snackbar action opening the worker log"),
 # book panel
 "sectionBook": ("Libro", "Book", {}, ""),
 "openEpub": ("Apri EPUB…", "Open EPUB…", {}, ""),
 "openAnotherEpub": ("Apri un altro EPUB…", "Open another EPUB…", {}, ""),
 "pickEpubDialogTitle": ("Scegli un EPUB", "Choose an EPUB", {}, ""),
 "noCover": ("Nessuna\ncopertina", "No\ncover", {}, ""),
 "chooseCover": ("Scegli copertina", "Choose cover", {}, ""),
 "useEpubCover": ("Usa copertina EPUB", "Use EPUB cover", {}, ""),
 "fieldTitle": ("Titolo (Album)", "Title (Album)", {}, ""),
 "fieldAuthor": ("Autore (Artista)", "Author (Artist)", {}, ""),
 "fieldYear": ("Anno", "Year", {}, ""),
 "fieldGenre": ("Genere", "Genre", {}, ""),
 "bookLanguage": ("Lingua del libro (dc:language): {value}", "Book language (dc:language): {value}", {"value": S},
                  "Language declared in the EPUB metadata"),
 "bookLanguageMissing": ("non indicata nell'EPUB", "not declared in the EPUB", {}, ""),
 "bookLanguageUndetermined": ("{code} (non determinata)", "{code} (undetermined)", {"code": S}, "dc:language 'und' (ISO 639-2: undetermined)"),
 "languageName": ("{code, select, it{italiano} en{inglese} fr{francese} de{tedesco} es{spagnolo} pt{portoghese} nl{olandese} other{sconosciuta}}",
                  "{code, select, it{Italian} en{English} fr{French} de{German} es{Spanish} pt{Portuguese} nl{Dutch} other{unknown}}",
                  {"code": S}, "Name of a language from its primary ISO 639-1 subtag"),
 # chapters card
 "sectionChapters": ("Capitoli", "Chapters", {}, ""),
 "chaptersSelectedOf": ("{selected} di {total} selezionati", "{selected} of {total} selected", {"selected": I, "total": I}, ""),
 "wordsCount": ("{count, plural, =1{1 parola} other{{count} parole}}", "{count, plural, =1{1 word} other{{count} words}}", {"count": I}, ""),
 "paragraphsCount": ("{count, plural, =1{1 paragrafo} other{{count} paragrafi}}", "{count, plural, =1{1 paragraph} other{{count} paragraphs}}", {"count": I}, ""),
 "reviewChaptersButton": ("Rivedi capitoli (rinomina, unisci, dividi, riordina)", "Review chapters (rename, merge, split, reorder)", {}, ""),
 # voice panel
 "sectionVoice": ("Voce", "Voice", {}, ""),
 "voiceOfEngine": ("Voce {engine}", "{engine} voice", {"engine": S}, ""),
 "voiceFemale": ("femminile", "female", {}, ""),
 "voiceMale": ("maschile", "male", {}, ""),
 "reloadVoices": ("Ricarica voci", "Reload voices", {}, ""),
 "speed": ("Velocità", "Speed", {}, ""),
 "sampleTextLabel": ("Testo del campione (facoltativo)", "Sample text (optional)", {}, ""),
 "sampleTextHelper": ("Vuoto = inizio del primo capitolo selezionato", "Empty = beginning of the first selected chapter", {}, ""),
 "generateSample": ("Genera campione", "Generate sample", {}, ""),
 "stopPlayback": ("Ferma", "Stop", {}, ""),
 "replaySample": ("Riascolta", "Play again", {}, ""),
 "noPiperVoices": ("Nessuna voce Piper italiana in {dir}", "No Italian Piper voices in {dir}", {"dir": S}, ""),
 "piperFallbackHint": ("Piper (motore predefinito, molto più veloce) non ha voci italiane in {dir}: uso Kokoro. Scarica le voci Piper (vedi README) e riavvia l'app.",
                       "Piper (the default, much faster engine) has no Italian voices in {dir}: using Kokoro. Download the Piper voices (see README) and restart the app.", {"dir": S}, ""),
 "noVoices": ("Nessuna voce disponibile", "No voices available", {}, ""),
 # output panel
 "sectionOutput": ("Uscita", "Output", {}, ""),
 "chooseFolder": ("Scegli cartella", "Choose folder", {}, ""),
 "outputFolderDialogTitle": ("Cartella di destinazione", "Destination folder", {}, ""),
 "subfolderPerBook": ("Crea una cartella per ogni libro (Autore - Titolo)", "Create a folder per book (Author - Title)", {}, ""),
 "subfolderPerBookSubtitle": ("MP3, immagini e file JSON finiscono in questa cartella; il nome segue i campi Autore e Titolo",
                              "MP3s, images and JSON files go into this folder; its name follows the Author and Title fields", {}, ""),
 "mp3Quality": ("Qualità MP3 (mono):", "MP3 quality (mono):", {}, ""),
 "bitrateRecommended": ("{kbps} kbps (consigliato)", "{kbps} kbps (recommended)", {"kbps": I}, ""),
 "bitrate": ("{kbps} kbps", "{kbps} kbps", {"kbps": I}, ""),
 "overwriteTitle": ("Rigenera i capitoli già presenti", "Regenerate chapters that already exist", {}, ""),
 "overwriteSubtitle": ("Se disattivato, gli MP3 già completati vengono saltati (ripresa conversione)",
                       "When off, MP3s that are already complete are skipped (resume)", {}, ""),
 "exportImagesTitle": ("Esporta immagini e sincronizzazione (SYLT)", "Export images and sync (SYLT)", {}, ""),
 "exportImagesSubtitle": ("Le immagini del libro vanno in images/; ogni MP3 riceve i tag SYLT e USLT (LRC) con il momento in cui compare ciascuna immagine, più un file JSON",
                          "The book's images go to images/; each MP3 gets SYLT and USLT (LRC) tags with the time each image appears, plus a JSON file", {}, ""),
 "imagesCount": ("{count, plural, =1{1 immagine} other{{count} immagini}}", "{count, plural, =1{1 image} other{{count} images}}", {"count": I}, "Chapter review: images in the chapter"),
 "imagesTooltip": ("Immagini nel capitolo (esportate con i tag SYLT se l'opzione è attiva)", "Images in this chapter (exported with SYLT tags when the option is on)", {}, ""),
 "destination": ("Destinazione: {path}", "Destination: {path}", {"path": S}, ""),
 "destinationTooltip": ("Cartella in cui verranno scritti i file di questo libro", "Folder where this book's files will be written", {}, ""),
 "startConversion": ("{count, plural, =1{Avvia conversione (1 capitolo)} other{Avvia conversione ({count} capitoli)}}",
                     "{count, plural, =1{Start conversion (1 chapter)} other{Start conversion ({count} chapters)}}", {"count": I}, ""),
 "noChapterSelected": ("Nessun capitolo selezionato", "No chapter selected", {}, ""),
 "errorOpenEpub": ("Errore apertura EPUB: {details}", "Could not open the EPUB: {details}", {"details": S}, ""),
 "errorNoText": ("Nessun testo trovato nell'EPUB", "No text found in the EPUB", {}, ""),
 "errorSample": ("Errore campione: {details}", "Sample failed: {details}", {"details": S}, ""),
 # settings dialog
 "settingsTitle": ("Impostazioni", "Settings", {}, ""),
 "pythonLabel": ("Interprete Python (venv con kokoro / piper-tts)", "Python interpreter (venv with kokoro / piper-tts)", {}, ""),
 "defaultValue": ("Predefinito: {value}", "Default: {value}", {"value": S}, ""),
 "workerScriptLabel": ("Script del worker (vuoto = automatico)", "Worker script (empty = automatic)", {}, ""),
 "automaticValue": ("Automatico: {value}", "Automatic: {value}", {"value": S}, ""),
 "piperDirLabel": ("Cartella modelli Piper (*.onnx + *.onnx.json)", "Piper models folder (*.onnx + *.onnx.json)", {}, ""),
 "piperDirDialogTitle": ("Cartella modelli Piper", "Piper models folder", {}, ""),
 "saveAndRestartWorker": ("Salva e riavvia worker", "Save and restart worker", {}, ""),
 "workerLogTitle": ("Log del worker", "Worker log", {}, ""),
 # chapter review
 "reviewTitle": ("Capitoli ({selected}/{total} selezionati)", "Chapters ({selected}/{total} selected)", {"selected": I, "total": I}, ""),
 "selectAll": ("Tutti", "All", {}, ""),
 "selectNone": ("Nessuno", "None", {}, ""),
 "previewText": ("Anteprima testo", "Preview text", {}, ""),
 "split": ("Dividi", "Split", {}, ""),
 "mergeWithNext": ("Unisci con il successivo", "Merge with next", {}, ""),
 "undo": ("Annulla modifica", "Undo", {}, "Chapter review: undo the last edit"),
 "undoTooltip": ("Annulla l'ultima modifica: {action} (Ctrl+Z)", "Undo the last edit: {action} (Ctrl+Z)", {"action": S}, ""),
 "undoNothing": ("Nessuna modifica da annullare", "Nothing to undo", {}, ""),
 "undoDone": ("Annullato: {action}", "Undone: {action}", {"action": S}, "Snackbar after an undo"),
 "editMerge": ("unione capitoli", "merge chapters", {}, "Name of an undoable edit"),
 "editSplit": ("divisione capitolo", "split chapter", {}, "Name of an undoable edit"),
 "editRename": ("modifica titolo", "rename", {}, "Name of an undoable edit"),
 "editReorder": ("spostamento", "reorder", {}, "Name of an undoable edit"),
 "editSelection": ("selezione", "selection", {}, "Name of an undoable edit"),
 "copyAll": ("Copia tutto", "Copy all", {}, "Chapter text viewer: copy the whole text"),
 "copiedToClipboard": ("Testo del capitolo copiato negli appunti", "Chapter text copied to the clipboard", {}, ""),
 "flagHtmlToc": ("indice nel libro", "in-book table of contents", {}, "Chapter flag: page is the book's own table of contents"),
 "done": ("Fatto", "Done", {}, ""),
 "onlyOneParagraph": ("Il capitolo ha un solo paragrafo", "The chapter has only one paragraph", {}, ""),
 "splitDialogTitle": ("Dividi \"{title}\"", "Split \"{title}\"", {"title": S}, ""),
 "splitInstruction": ("Tocca il paragrafo con cui deve iniziare il nuovo capitolo.", "Tap the paragraph the new chapter should start with.", {}, ""),
 "newChapterTitle": ("Titolo del nuovo capitolo", "Title of the new chapter", {}, ""),
 "flagNonNarrativeTitle": ("titolo non narrativo", "non-narrative title", {}, "Chapter flag"),
 "flagEpubType": ("marcato come front/back matter", "marked as front/back matter", {}, "Chapter flag"),
 "flagFileName": ("nome file", "file name", {}, "Chapter flag"),
 "flagNonLinear": ("fuori sequenza", "out of reading order", {}, "Chapter flag"),
 "flagVeryShort": ("molto breve", "very short", {}, "Chapter flag"),
 # progress
 "progressTitle": ("Conversione", "Conversion", {}, ""),
 "statusStarting": ("Avvio (caricamento modello)…", "Starting (loading model)…", {}, ""),
 "statusChapterOf": ("Capitolo {current} di {total}", "Chapter {current} of {total}", {"current": I, "total": I}, ""),
 "statusCancelling": ("Annullamento in corso…", "Cancelling…", {}, ""),
 "statusDone": ("Completato!", "Completed!", {}, ""),
 "statusCancelled": ("Conversione annullata", "Conversion cancelled", {}, ""),
 "statusError": ("Errore", "Error", {}, ""),
 "encodingMp3": ("Codifica MP3…", "Encoding MP3…", {}, ""),
 "blockOf": ("Blocco {current} / {total}", "Block {current} / {total}", {"current": I, "total": I}, ""),
 "overallPercent": ("Totale: {percent}%", "Overall: {percent}%", {"percent": S}, ""),
 "elapsedTime": ("Tempo trascorso: {time}", "Elapsed: {time}", {"time": S}, ""),
 "remainingTime": ("Tempo stimato rimanente: {time}", "Estimated time left: {time}", {"time": S}, ""),
 "folderPath": ("Cartella: {path}", "Folder: {path}", {"path": S}, ""),
 "filesHeader": ("File", "Files", {}, ""),
 "fileCreated": ("creato: {name}", "created: {name}", {"name": S}, ""),
 "fileSkipped": ("già presente: {name}", "already present: {name}", {"name": S}, ""),
 "openFolder": ("Apri cartella", "Open folder", {}, ""),
 # errors from the Dart worker client
 "errWorkerScriptMissing": ("Script del worker non trovato: {path} (controlla le Impostazioni)", "Worker script not found: {path} (check Settings)", {"path": S}, ""),
 "errPythonMissing": ("Interprete Python non trovato: {path} (controlla le Impostazioni)", "Python interpreter not found: {path} (check Settings)", {"path": S}, ""),
 "errWorkerStartFailed": ("Impossibile avviare il worker: {details}", "Could not start the worker: {details}", {"details": S}, ""),
 "errWorkerExitedAtStart": ("Il worker si è chiuso all'avvio (codice {code}). Ultime righe:\n{log}", "The worker exited at startup (code {code}). Last lines:\n{log}", {"code": S, "log": S}, ""),
 "errWorkerTimeout": ("Timeout in attesa del worker", "Timed out waiting for the worker", {}, ""),
 "errWorkerCrashed": ("Il worker è terminato inaspettatamente (codice {code})", "The worker stopped unexpectedly (code {code})", {"code": S}, ""),
 "errNoResponse": ("Nessuna risposta dal worker", "No response from the worker", {}, ""),
 "errCancelled": ("Annullato", "Cancelled", {}, ""),
 # errors reported by the Python worker (by code)
 "errKokoroSetup": ("Kokoro non disponibile: verifica che il venv contenga 'kokoro' e che i pesi hexgrad/Kokoro-82M siano in ~/.cache/huggingface/hub. Dettaglio: {details}",
                    "Kokoro is not available: check that the venv contains 'kokoro' and that the hexgrad/Kokoro-82M weights are in ~/.cache/huggingface/hub. Details: {details}", {"details": S}, ""),
 "errKokoroVoice": ("Voce Kokoro '{voice}' non trovata nella cache locale. Dettaglio: {details}", "Kokoro voice '{voice}' not found in the local cache. Details: {details}", {"voice": S, "details": S}, ""),
 "errPiperModel": ("Modello Piper '{voice}' non trovato in {dir}. Scarica {voice}.onnx e {voice}.onnx.json da huggingface.co/rhasspy/piper-voices.",
                   "Piper model '{voice}' not found in {dir}. Download {voice}.onnx and {voice}.onnx.json from huggingface.co/rhasspy/piper-voices.", {"voice": S, "dir": S}, ""),
 "errPiperNotInstalled": ("piper-tts non è installato nel venv Python (pip install piper-tts).", "piper-tts is not installed in the Python venv (pip install piper-tts).", {}, ""),
 "errFfmpegMissing": ("ffmpeg non trovato. Installa con: sudo apt install ffmpeg", "ffmpeg not found. Install it with: sudo apt install ffmpeg", {}, ""),
 "errFfmpegFailed": ("Codifica ffmpeg non riuscita (codice {code}): {details}", "ffmpeg encoding failed (code {code}): {details}", {"code": S, "details": S}, ""),
 "errEpubInvalid": ("EPUB non valido o danneggiato: {details}", "Invalid or damaged EPUB: {details}", {"details": S}, ""),
 "errFileNotFound": ("File non trovato: {path}", "File not found: {path}", {"path": S}, ""),
 "errUnknownEngine": ("Motore sconosciuto: {engine}", "Unknown engine: {engine}", {"engine": S}, ""),
 "errSampleRate": ("Frequenza di campionamento incoerente tra i blocchi audio", "Inconsistent sample rate between audio blocks", {}, ""),
 "errInternal": ("Errore del worker: {details}", "Worker error: {details}", {"details": S}, ""),
}

root = Path(__file__).resolve().parents[1] / "lib" / "l10n"
it = {"@@locale": "it"}
en = {"@@locale": "en"}
for k, (vi, ve, ph, desc) in T.items():
    it[k] = vi
    meta = {}
    if desc:
        meta["description"] = desc
    if ph:
        meta["placeholders"] = {n: {"type": t} for n, t in ph.items()}
    if meta:
        it["@" + k] = meta
    en[k] = ve
for name, d in (("app_it.arb", it), ("app_en.arb", en)):
    (root / name).write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"{len(T)} keys written to {root}")
