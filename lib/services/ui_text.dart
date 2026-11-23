import '../l10n/app_localizations.dart';
import 'worker_process_client.dart';

/// A UI message produced outside the widget tree (e.g. in AppState) and localized when shown.
typedef L10nText = String Function(AppLocalizations l);

/// Localized text for an error coming from the worker or the worker client.
String describeError(AppLocalizations l, Object e) {
  if (e is! WorkerException) return l.errInternal(e.toString());
  final p = e.params;
  String v(String k) => p[k] ?? '';
  return switch (e.code) {
    'worker_script_missing' => l.errWorkerScriptMissing(v('path')),
    'python_missing' => l.errPythonMissing(v('path')),
    'worker_start_failed' => l.errWorkerStartFailed(v('details')),
    'worker_exited_at_start' => l.errWorkerExitedAtStart(v('code'), v('log')),
    'worker_timeout' => l.errWorkerTimeout,
    'worker_crashed' => l.errWorkerCrashed(v('code')),
    'no_response' => l.errNoResponse,
    'cancelled' => l.errCancelled,
    'kokoro_setup' => l.errKokoroSetup(v('details')),
    'kokoro_voice_missing' => l.errKokoroVoice(v('voice'), v('details')),
    'piper_model_missing' => l.errPiperModel(v('voice'), v('dir')),
    'piper_not_installed' => l.errPiperNotInstalled,
    'ffmpeg_missing' => l.errFfmpegMissing,
    'ffmpeg_failed' => l.errFfmpegFailed(v('code'), v('details')),
    'epub_invalid' => l.errEpubInvalid(v('details')),
    'file_not_found' => l.errFileNotFound(v('path')),
    'unknown_engine' => l.errUnknownEngine(v('engine')),
    'sample_rate_mismatch' => l.errSampleRate,
    'reading_language_unsupported' => l.errReadingLanguage(v('language'), v('engine')),
    _ => l.errInternal(p['details'] ?? e.message),
  };
}

/// Localized label of a chapter flag produced by worker/epub_parser.py.
String chapterFlagLabel(AppLocalizations l, String flag) => switch (flag) {
  'titolo-non-narrativo' => l.flagNonNarrativeTitle,
  'epub:type' => l.flagEpubType,
  'nome-file' => l.flagFileName,
  'non-lineare' => l.flagNonLinear,
  'molto-breve' => l.flagVeryShort,
  'indice-html' => l.flagHtmlToc,
  _ => flag,
};

const _knownLanguages = {'it', 'en', 'fr', 'de', 'es', 'pt', 'nl', 'eo'};

/// "it (italiano)" for a dc:language value such as "it" or "it-IT"; a fallback when missing.
String bookLanguageLabel(AppLocalizations l, String raw) {
  final code = raw.trim();
  if (code.isEmpty) return l.bookLanguageMissing;
  final primary = code.split(RegExp('[-_]')).first.toLowerCase();
  if (primary == 'und') return l.bookLanguageUndetermined(code);
  return _knownLanguages.contains(primary) ? '$code (${l.languageName(primary)})' : code;
}
