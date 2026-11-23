import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:path/path.dart' as p;

import '../models/book_metadata.dart';
import '../models/chapter_item.dart';
import '../models/tts_engine_config.dart';
import 'audio_sample_player.dart';
import 'settings_store.dart';
import 'ui_text.dart';
import 'worker_process_client.dart';

/// Same rules as worker/audio_encoder.py sanitize_filename (keeps accented letters).
String sanitizeFileName(String s, {int maxLen = 120, String fallback = 'Capitolo'}) {
  var out = s.replaceAll(RegExp(r'[/\\:*?"<>|\x00-\x1f]'), ' ').replaceAll(RegExp(r'\s+'), ' ').trim();
  out = out.replaceAll(RegExp(r'^\.+|[. ]+$'), '');
  if (out.length > maxLen) out = out.substring(0, maxLen).replaceAll(RegExp(r'[. ]+$'), '');
  if (out.isEmpty) return fallback;
  // Windows reserved device names (CON, NUL, COM1, ...) are not valid file/folder names.
  if (RegExp(r'^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$', caseSensitive: false).hasMatch(out)) return '_$out';
  return out;
}

/// Per-book folder name: "Author - Title", or just the title without an author, or the EPUB file name
/// (without extension) when both are empty. Same sanitizing rules as the chapter files (Windows-safe).
String bookFolderName({String author = '', String title = '', String? epubPath}) {
  final a = sanitizeFileName(author, fallback: '');
  final t = sanitizeFileName(title, fallback: '');
  if (a.isNotEmpty && t.isNotEmpty) return sanitizeFileName('$a - $t', maxLen: 150);
  if (t.isNotEmpty) return t;
  final stem = epubPath == null ? '' : sanitizeFileName(p.basenameWithoutExtension(epubPath), fallback: '');
  if (stem.isNotEmpty) return stem;
  return a.isNotEmpty ? a : 'Audiolibro';
}

class AppState extends ChangeNotifier {
  AppState(this.settings)
    : worker = WorkerProcessClient(pythonPath: settings.pythonPath, scriptPath: settings.workerScript),
      config = TtsEngineConfig(
        engine: TtsEngine.fromId(settings.engine),
        voice: settings.voiceFor(settings.engine),
        speed: settings.speed,
      );

  final SettingsStore settings;
  final WorkerProcessClient worker;
  final AudioSamplePlayer player = AudioSamplePlayer();
  final TtsEngineConfig config;

  String? epubPath;
  BookMetadata? metadata;
  List<ChapterItem> chapters = [];
  final Map<TtsEngine, List<VoiceInfo>> voices = {};
  L10nText? voicesError;

  static const supportedUiLanguages = ['it', 'en'];
  String get uiLanguage => supportedUiLanguages.contains(settings.uiLanguage) ? settings.uiLanguage : 'it';

  void setUiLanguage(String code) {
    if (!supportedUiLanguages.contains(code) || code == uiLanguage) return;
    settings.uiLanguage = code;
    notifyListeners();
  }

  /// Reading languages (pronunciation rules) sent to the worker. Voices are always Italian; Esperanto is
  /// read by an Italian Piper voice with espeak-ng's Esperanto rules, so it needs the Piper engine.
  static const readingLanguages = ['it', 'eo'];
  String _preferredReadingLanguage = 'it';

  /// What the user (or the book's dc:language) chose. Kept while Kokoro is selected, so switching back to
  /// Piper restores it. Not persisted: it belongs to the open book.
  String get preferredReadingLanguage => _preferredReadingLanguage;

  /// Effective reading language: Kokoro can only read Italian.
  String get readingLanguage => esperantoAvailable ? _preferredReadingLanguage : 'it';
  bool get esperantoAvailable => config.engine == TtsEngine.piper;

  /// dc:language starts with "eo" (unreliable: the user can change the reading language).
  bool get bookLooksEsperanto => (metadata?.language ?? '').trim().toLowerCase().startsWith('eo');

  void setReadingLanguage(String code) {
    if (!readingLanguages.contains(code) || (code == 'eo' && !esperantoAvailable)) return;
    if (code == _preferredReadingLanguage) return;
    _preferredReadingLanguage = code;
    samplePath = null;
    notifyListeners();
  }

  /// Default for a newly opened book: Esperanto if its dc:language starts with "eo", otherwise Italian.
  void applyBookReadingLanguage() {
    _preferredReadingLanguage = bookLooksEsperanto ? 'eo' : 'it';
  }

  bool loadingEpub = false;
  bool loadingVoices = false;
  bool generatingSample = false;
  String? samplePath;
  String sampleText = '';
  L10nText? lastError;

  List<ChapterItem> get selectedChapters => chapters.where((c) => c.selected).toList();
  List<VoiceInfo> get currentVoices => voices[config.engine] ?? const [];

  String get bookOutputDir {
    final base = settings.outputDir;
    if (!settings.subfolderPerBook || (metadata == null && epubPath == null)) return base;
    return p.join(
      base,
      bookFolderName(author: metadata?.author ?? '', title: metadata?.title ?? '', epubPath: epubPath),
    );
  }

  void clearError() {
    lastError = null;
    notifyListeners();
  }

  void touch() => notifyListeners();

  Future<void> init() async {
    await loadVoices(config.engine);
    if (fallBackToKokoroIfNoPiper()) {
      await loadVoices(TtsEngine.kokoro);
      final dir = settings.piperModelsDir;
      voicesError = (l) => l.piperFallbackHint(dir);
      notifyListeners();
    }
  }

  /// Piper is the default, but without any Piper voice (or without piper-tts) the app starts on Kokoro
  /// (saved Kokoro voice, if_sara by default). The saved engine is not changed, so Piper is used again as
  /// soon as voices are installed. Returns true if it switched.
  bool fallBackToKokoroIfNoPiper() {
    if (config.engine != TtsEngine.piper || (voices[TtsEngine.piper]?.isNotEmpty ?? false)) return false;
    config.engine = TtsEngine.kokoro;
    config.voice = settings.voiceFor(TtsEngine.kokoro.id);
    return true;
  }

  Future<void> loadVoices(TtsEngine engine) async {
    loadingVoices = true;
    voicesError = null;
    notifyListeners();
    try {
      final r = await worker.request('list_voices', {
        'engine': engine.id,
        'language': 'it',
        'piper_models_dir': settings.piperModelsDir,
      });
      voices[engine] = (r['voices'] as List)
          .map((v) => VoiceInfo.fromJson(Map<String, dynamic>.from(v as Map)))
          .toList();
      if (engine == config.engine) _ensureValidVoice();
      if (voices[engine]!.isEmpty) {
        final dir = settings.piperModelsDir;
        voicesError = engine == TtsEngine.piper ? (l) => l.noPiperVoices(dir) : (l) => l.noVoices;
      }
    } catch (e) {
      voicesError = (l) => describeError(l, e);
    } finally {
      loadingVoices = false;
      notifyListeners();
    }
  }

  void _ensureValidVoice() {
    final list = currentVoices;
    if (list.isEmpty) return;
    if (!list.any((v) => v.id == config.voice)) {
      final saved = settings.voiceFor(config.engine.id);
      config.voice = list.any((v) => v.id == saved) ? saved : list.first.id;
    }
  }

  Future<void> setEngine(TtsEngine e) async {
    if (e == config.engine) return;
    config.engine = e;
    settings.engine = e.id;
    config.voice = settings.voiceFor(e.id);
    samplePath = null; // also needed because the effective reading language may change (Kokoro = Italian)
    notifyListeners();
    if (!voices.containsKey(e)) {
      await loadVoices(e);
    } else {
      _ensureValidVoice();
      notifyListeners();
    }
  }

  void setVoice(String v) {
    config.voice = v;
    settings.setVoiceFor(config.engine.id, v);
    samplePath = null;
    notifyListeners();
  }

  void setSpeed(double s) {
    config.speed = double.parse(s.toStringAsFixed(2));
    settings.speed = config.speed;
    notifyListeners();
  }

  Future<void> openEpub(String path) async {
    loadingEpub = true;
    lastError = null;
    notifyListeners();
    try {
      final r = await worker.request('inspect', {'epub': path});
      epubPath = path;
      metadata = BookMetadata.fromJson(Map<String, dynamic>.from(r['metadata'] as Map));
      chapters = (r['chapters'] as List).map((c) => ChapterItem.fromJson(Map<String, dynamic>.from(c as Map))).toList();
      applyBookReadingLanguage();
      _undo.clear();
      _renamingId = null;
      samplePath = null;
      if (chapters.isEmpty) lastError = (l) => l.errorNoText;
    } catch (e) {
      lastError = (l) => l.errorOpenEpub(describeError(l, e));
    } finally {
      loadingEpub = false;
      notifyListeners();
    }
  }

  /// First ~400 characters of the first selected chapter, cut at a sentence end.
  String defaultSampleText() {
    final first = selectedChapters.isNotEmpty ? selectedChapters.first : (chapters.isNotEmpty ? chapters.first : null);
    // Spoken text for the (Italian) voices, not UI text.
    if (first == null) {
      return readingLanguage == 'eo'
          ? 'Saluton! Ĉi tio estas specimeno de la elektita voĉo, kiu legas en Esperanto.'
          : 'Questo è un breve campione della voce selezionata, per valutarne timbro e velocità.';
    }
    final text = first.paragraphs.join(' ');
    if (text.length <= 450) return text;
    final cut = text.substring(0, 450);
    final end = cut.lastIndexOf(RegExp(r'[.!?…»]'));
    return end > 250 ? cut.substring(0, end + 1) : cut;
  }

  Future<void> generateSample() async {
    generatingSample = true;
    lastError = null;
    notifyListeners();
    try {
      final r = await worker.request('sample', {
        'engine': config.engine.id,
        'voice': config.voice,
        'speed': config.speed,
        'reading_language': readingLanguage,
        'text': sampleText.trim().isNotEmpty ? sampleText.trim() : defaultSampleText(),
        'piper_models_dir': settings.piperModelsDir,
      });
      samplePath = r['path'] as String;
      await player.play(samplePath!);
    } catch (e) {
      lastError = (l) => l.errorSample(describeError(l, e));
    } finally {
      generatingSample = false;
      notifyListeners();
    }
  }

  void setCustomCover(String? path) {
    metadata?.customCoverPath = path;
    notifyListeners();
  }

  void setOutputDir(String dir) {
    settings.outputDir = dir;
    notifyListeners();
  }

  // ---- chapter editing (used by ChapterReviewScreen)
  int _splitCounter = 0;

  /// Undo stack: a snapshot of the chapter list before each edit (paragraph strings are shared, only the
  /// lists are copied), so merge, split, rename, reorder and (de)selection can all be undone.
  final List<({ChapterEdit edit, List<ChapterItem> chapters})> _undo = [];
  static const _maxUndo = 100;
  String? _renamingId;

  bool get canUndo => _undo.isNotEmpty;
  ChapterEdit? get lastEdit => _undo.isEmpty ? null : _undo.last.edit;

  void _snapshot(ChapterEdit edit) {
    _undo.add((edit: edit, chapters: [for (final c in chapters) c.copy()]));
    if (_undo.length > _maxUndo) _undo.removeAt(0);
    if (edit != ChapterEdit.rename) _renamingId = null;
  }

  /// Restores the chapter list as it was before the last edit; returns which edit was undone.
  ChapterEdit? undo() {
    if (_undo.isEmpty) return null;
    final last = _undo.removeLast();
    chapters = last.chapters;
    _renamingId = null;
    notifyListeners();
    return last.edit;
  }

  /// Consecutive keystrokes in the same title are a single undo step.
  void rename(ChapterItem c, String title) {
    if (_renamingId != c.id) {
      _snapshot(ChapterEdit.rename);
      _renamingId = c.id;
    }
    c.title = title;
  }

  /// Ends the current rename undo step (title field lost focus / editing complete).
  void endRename() {
    _renamingId = null;
    notifyListeners();
  }

  void setSelected(ChapterItem c, bool v) {
    if (c.selected == v) return;
    _snapshot(ChapterEdit.selection);
    c.selected = v;
    notifyListeners();
  }

  /// [newIndex] is the final position (already adjusted for the removed item).
  void reorder(int oldIndex, int newIndex) {
    if (oldIndex == newIndex) return;
    _snapshot(ChapterEdit.reorder);
    final c = chapters.removeAt(oldIndex);
    chapters.insert(newIndex, c);
    notifyListeners();
  }

  void mergeWithNext(int index) {
    if (index < 0 || index >= chapters.length - 1) return;
    _snapshot(ChapterEdit.merge);
    final a = chapters[index], b = chapters.removeAt(index + 1);
    a.images = [...a.images, ...b.images.map((im) => im.shifted(a.paragraphs.length))];
    a.paragraphs = [...a.paragraphs, ...b.paragraphs];
    a.selected = a.selected || b.selected;
    a.flags = [];
    notifyListeners();
  }

  void split(int index, int paragraphIndex, String newTitle) {
    final c = chapters[index];
    if (paragraphIndex <= 0 || paragraphIndex >= c.paragraphs.length) return;
    _snapshot(ChapterEdit.split);
    final tail = ChapterItem(
      id: '${c.id}_s${++_splitCounter}',
      title: newTitle.trim().isEmpty ? '${c.title} (2)' : newTitle.trim(),
      paragraphs: c.paragraphs.sublist(paragraphIndex),
      selected: c.selected,
      source: c.source,
      // an image just before the split point stays at the end of the first part
      images: [
        for (final im in c.images)
          if (im.para > paragraphIndex) im.shifted(-paragraphIndex),
      ],
    );
    c.images = [
      for (final im in c.images)
        if (im.para <= paragraphIndex) im,
    ];
    c.paragraphs = c.paragraphs.sublist(0, paragraphIndex);
    chapters.insert(index + 1, tail);
    notifyListeners();
  }

  void setAllSelected(bool v) {
    if (chapters.every((c) => c.selected == v)) return;
    _snapshot(ChapterEdit.selection);
    for (final c in chapters) {
      c.selected = v;
    }
    notifyListeners();
  }

  // ---- conversion
  Map<String, dynamic> buildConvertRequest() {
    final sel = selectedChapters;
    return {
      'engine': config.engine.id,
      'voice': config.voice,
      'speed': config.speed,
      'reading_language': readingLanguage,
      'piper_models_dir': settings.piperModelsDir,
      'output_dir': bookOutputDir,
      'bitrate': settings.bitrate,
      'overwrite': settings.overwrite,
      'epub': epubPath,
      'export_images': settings.exportImages,
      'cover': metadata?.effectiveCover,
      'metadata': metadata?.toWorkerJson() ?? {},
      'chapters': [
        for (var i = 0; i < sel.length; i++)
          {
            'index': i + 1,
            'title': sel[i].title.trim(),
            'paragraphs': sel[i].paragraphs,
            if (settings.exportImages) 'images': [for (final im in sel[i].images) im.toJson()],
          },
      ],
    };
  }

  Future<WorkerJob> startConversion() => worker.start('convert', buildConvertRequest());

  Future<void> applySettings({required String python, required String script, required String piperDir}) async {
    settings.pythonPath = python;
    settings.workerScriptOverride = script;
    settings.piperModelsDir = piperDir;
    await worker.restart(python: settings.pythonPath, script: settings.workerScript);
    voices.clear();
    await loadVoices(config.engine);
  }

  @override
  void dispose() {
    player.dispose();
    worker.dispose();
    super.dispose();
  }
}

/// Kinds of undoable edits in the chapter review.
enum ChapterEdit { merge, split, rename, reorder, selection }
