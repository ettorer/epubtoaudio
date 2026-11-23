import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:path/path.dart' as p;
import 'package:material_ui/material_ui.dart';

import '../l10n/app_localizations.dart';
import '../models/tts_engine_config.dart';
import '../services/app_state.dart';
import '../services/ui_text.dart';
import '../widgets/ui_language_dropdown.dart';
import 'chapter_review_screen.dart';
import 'conversion_progress_screen.dart';
import 'settings_dialog.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key, required this.state});
  final AppState state;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  AppState get s => widget.state;
  AppLocalizations get l => AppLocalizations.of(context);
  final _title = TextEditingController();
  final _author = TextEditingController();
  final _year = TextEditingController();
  final _genre = TextEditingController(text: 'Audiobook');
  final _sample = TextEditingController();
  String? _boundEpub;

  @override
  void initState() {
    super.initState();
    s.addListener(_onState);
  }

  @override
  void dispose() {
    s.removeListener(_onState);
    super.dispose();
  }

  void _onState() {
    final md = s.metadata;
    if (md != null && s.epubPath != _boundEpub) {
      _boundEpub = s.epubPath;
      _title.text = md.title;
      _author.text = md.author;
      _year.text = md.year;
      _genre.text = md.genre;
    }
    final err = s.lastError;
    if (err != null && mounted) {
      s.lastError = null;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(err(l)),
          duration: const Duration(seconds: 8),
          action: SnackBarAction(label: l.actionLog, onPressed: () => showWorkerLog(context, s)),
        ),
      );
    }
  }

  Future<void> _pickEpub() async {
    final f = await FilePicker.pickFile(
      dialogTitle: l.pickEpubDialogTitle,
      type: FileType.custom,
      allowedExtensions: const ['epub'],
    );
    final path = f?.path;
    if (path != null) await s.openEpub(path);
  }

  Future<void> _pickCover() async {
    final f = await FilePicker.pickFile(
      dialogTitle: l.chooseCover,
      type: FileType.custom,
      allowedExtensions: const ['png', 'jpg', 'jpeg', 'webp'],
    );
    if (f?.path != null) s.setCustomCover(f!.path);
  }

  Future<void> _pickOutput() async {
    final uri = await FilePicker.pickDirectory(
      dialogTitle: l.outputFolderDialogTitle,
      initialDirectory: s.settings.outputDir,
    );
    if (uri != null) s.setOutputDir(uri.toFilePath());
  }

  Future<void> _startConversion() async {
    final md = s.metadata!;
    md
      ..title = _title.text.trim()
      ..author = _author.text.trim()
      ..year = _year.text.trim()
      ..genre = _genre.text.trim().isEmpty ? 'Audiobook' : _genre.text.trim();
    if (s.selectedChapters.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(l.noChapterSelected)));
      return;
    }
    await Navigator.of(context).push(MaterialPageRoute(builder: (_) => ConversionProgressScreen(state: s)));
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: s,
      builder: (context, _) => Scaffold(
        appBar: AppBar(
          title: Text(l.appTitle),
          actions: [
            UiLanguageDropdown(state: s),
            const SizedBox(width: 8),
            IconButton(
              tooltip: l.tooltipWorkerLog,
              icon: const Icon(Icons.terminal),
              onPressed: () => showWorkerLog(context, s),
            ),
            IconButton(
              tooltip: l.tooltipSettings,
              icon: const Icon(Icons.settings),
              onPressed: () => showSettingsDialog(context, s),
            ),
          ],
        ),
        body: LayoutBuilder(
          builder: (context, c) {
            final wide = c.maxWidth > 1000;
            final left = _bookPanel(context);
            final right = _voicePanel(context);
            return SingleChildScrollView(
              padding: const EdgeInsets.all(16),
              child: wide
                  ? Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(child: left),
                        const SizedBox(width: 16),
                        Expanded(child: right),
                      ],
                    )
                  : Column(children: [left, const SizedBox(height: 16), right]),
            );
          },
        ),
      ),
    );
  }

  Widget _card(String title, List<Widget> children) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(title, style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 12),
          ...children,
        ],
      ),
    ),
  );

  String _voiceLabel(VoiceInfo v) => switch (v.gender) {
    'F' => '${v.name} (${l.voiceFemale})',
    'M' => '${v.name} (${l.voiceMale})',
    _ => v.name,
  };

  Widget _bookPanel(BuildContext context) {
    final md = s.metadata;
    final cover = md?.effectiveCover;
    return Column(
      children: [
        _card(l.sectionBook, [
          Row(
            children: [
              FilledButton.icon(
                onPressed: s.loadingEpub ? null : _pickEpub,
                icon: const Icon(Icons.menu_book),
                label: Text(md == null ? l.openEpub : l.openAnotherEpub),
              ),
              const SizedBox(width: 12),
              if (s.loadingEpub)
                const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2)),
              if (s.epubPath != null && !s.loadingEpub)
                Expanded(child: Text(p.basename(s.epubPath!), overflow: TextOverflow.ellipsis)),
            ],
          ),
          if (md != null) ...[
            const SizedBox(height: 16),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Column(
                  children: [
                    Container(
                      width: 160,
                      height: 220,
                      decoration: BoxDecoration(border: Border.all(color: Theme.of(context).dividerColor)),
                      child: cover != null && File(cover).existsSync()
                          ? Image.file(File(cover), fit: BoxFit.contain, key: ValueKey(cover))
                          : Center(child: Text(l.noCover, textAlign: TextAlign.center)),
                    ),
                    const SizedBox(height: 8),
                    OutlinedButton.icon(
                      onPressed: _pickCover,
                      icon: const Icon(Icons.image),
                      label: Text(l.chooseCover),
                    ),
                    if (md.customCoverPath != null)
                      TextButton(onPressed: () => s.setCustomCover(null), child: Text(l.useEpubCover)),
                  ],
                ),
                const SizedBox(width: 16),
                Expanded(
                  child: Column(
                    children: [
                      TextField(
                        controller: _title,
                        onChanged: (v) {
                          md.title = v.trim();
                          s.touch();
                        },
                        decoration: InputDecoration(labelText: l.fieldTitle),
                      ),
                      TextField(
                        controller: _author,
                        onChanged: (v) {
                          md.author = v.trim();
                          s.touch();
                        },
                        decoration: InputDecoration(labelText: l.fieldAuthor),
                      ),
                      Row(
                        children: [
                          Expanded(
                            child: TextField(
                              controller: _year,
                              onChanged: (v) {
                                md.year = v.trim();
                                s.touch();
                              },
                              decoration: InputDecoration(labelText: l.fieldYear),
                            ),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: TextField(
                              controller: _genre,
                              onChanged: (v) {
                                md.genre = v.trim();
                                s.touch();
                              },
                              decoration: InputDecoration(labelText: l.fieldGenre),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      Align(
                        alignment: Alignment.centerLeft,
                        child: Text(
                          l.bookLanguage(bookLanguageLabel(l, md.language)),
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ],
        ]),
        if (md != null)
          _card(l.sectionChapters, [
            Text(
              '${l.chaptersSelectedOf(s.selectedChapters.length, s.chapters.length)} · '
              '${l.wordsCount(s.selectedChapters.fold<int>(0, (n, c) => n + c.wordCount))}',
            ),
            const SizedBox(height: 8),
            SizedBox(
              height: 220,
              child: ListView(
                children: [
                  for (final c in s.chapters)
                    Text(
                      '${c.selected ? '☑' : '☐'}  ${c.title}  (${l.wordsCount(c.wordCount)})',
                      style: TextStyle(color: c.selected ? null : Theme.of(context).disabledColor),
                      overflow: TextOverflow.ellipsis,
                    ),
                ],
              ),
            ),
            const SizedBox(height: 8),
            OutlinedButton.icon(
              onPressed: () =>
                  Navigator.of(context).push(MaterialPageRoute(builder: (_) => ChapterReviewScreen(state: s))),
              icon: const Icon(Icons.edit_note),
              label: Text(l.reviewChaptersButton),
            ),
          ]),
      ],
    );
  }

  /// Italian / Esperanto. Esperanto is Piper-only: with Kokoro it is disabled, the field shows Italian and a
  /// hint explains why (the user's choice comes back when Piper is selected again).
  Widget _readingLanguageField() {
    final eoOk = s.esperantoAvailable;
    final String? helper;
    if (!eoOk) {
      helper = s.bookLooksEsperanto ? l.esperantoBookNeedsPiper : l.esperantoNeedsPiper;
    } else {
      helper = s.readingLanguage == 'eo' ? l.readingLanguageEoHelper : null;
    }
    return DropdownButtonFormField<String>(
      key: ValueKey('reading-${s.config.engine.id}-${s.readingLanguage}'),
      initialValue: s.readingLanguage,
      decoration: InputDecoration(
        labelText: l.readingLanguage,
        prefixIcon: const Icon(Icons.translate),
        helperText: helper,
        helperMaxLines: 2,
      ),
      items: [
        DropdownMenuItem(value: 'it', child: Text(l.readingLanguageIt)),
        DropdownMenuItem(
          value: 'eo',
          enabled: eoOk,
          child: Text(eoOk ? l.readingLanguageEo : '${l.readingLanguageEo} (Piper)'),
        ),
      ],
      onChanged: (v) => v == null ? null : s.setReadingLanguage(v),
    );
  }

  Widget _voicePanel(BuildContext context) {
    final voices = s.currentVoices;
    final voiceValue = voices.any((v) => v.id == s.config.voice) ? s.config.voice : null;
    return Column(
      children: [
        _card(l.sectionVoice, [
          SegmentedButton<TtsEngine>(
            segments: const [
              ButtonSegment(value: TtsEngine.piper, label: Text('Piper'), icon: Icon(Icons.graphic_eq)),
              ButtonSegment(value: TtsEngine.kokoro, label: Text('Kokoro'), icon: Icon(Icons.record_voice_over)),
            ],
            selected: {s.config.engine},
            onSelectionChanged: (sel) => s.setEngine(sel.first),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: DropdownButtonFormField<String>(
                  key: ValueKey('${s.config.engine.id}-${voices.length}'),
                  initialValue: voiceValue,
                  decoration: InputDecoration(labelText: l.voiceOfEngine(s.config.engine.label)),
                  items: [
                    for (final v in voices) DropdownMenuItem(value: v.id, child: Text('${_voiceLabel(v)}  ·  ${v.id}')),
                  ],
                  onChanged: (v) => v == null ? null : s.setVoice(v),
                ),
              ),
              if (s.loadingVoices)
                const Padding(
                  padding: EdgeInsets.all(8),
                  child: SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)),
                ),
              IconButton(
                tooltip: l.reloadVoices,
                onPressed: () => s.loadVoices(s.config.engine),
                icon: const Icon(Icons.refresh),
              ),
            ],
          ),
          if (s.voicesError != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(s.voicesError!(l), style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ),
          const SizedBox(height: 12),
          _readingLanguageField(),
          const SizedBox(height: 12),
          Row(
            children: [
              Text(l.speed),
              Expanded(
                child: Slider(
                  value: s.config.speed,
                  min: 0.5,
                  max: 2.0,
                  divisions: 30,
                  label: '${s.config.speed.toStringAsFixed(2)}×',
                  onChanged: s.setSpeed,
                ),
              ),
              SizedBox(width: 50, child: Text('${s.config.speed.toStringAsFixed(2)}×')),
            ],
          ),
          TextField(
            controller: _sample,
            minLines: 1,
            maxLines: 3,
            onChanged: (v) => s.sampleText = v,
            decoration: InputDecoration(labelText: l.sampleTextLabel, helperText: l.sampleTextHelper),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              FilledButton.tonalIcon(
                onPressed: s.generatingSample || voiceValue == null ? null : s.generateSample,
                icon: s.generatingSample
                    ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                    : const Icon(Icons.play_circle),
                label: Text(l.generateSample),
              ),
              const SizedBox(width: 8),
              if (s.samplePath != null) ...[
                StreamBuilder<bool>(
                  stream: s.player.playing,
                  builder: (context, snap) => snap.data == true
                      ? IconButton(tooltip: l.stopPlayback, onPressed: s.player.stop, icon: const Icon(Icons.stop))
                      : IconButton(
                          tooltip: l.replaySample,
                          onPressed: () => s.player.play(s.samplePath!),
                          icon: const Icon(Icons.replay),
                        ),
                ),
              ],
            ],
          ),
        ]),
        _card(l.sectionOutput, [
          Row(
            children: [
              Expanded(child: Text(s.settings.outputDir, overflow: TextOverflow.ellipsis)),
              OutlinedButton.icon(onPressed: _pickOutput, icon: const Icon(Icons.folder), label: Text(l.chooseFolder)),
            ],
          ),
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            value: s.settings.subfolderPerBook,
            onChanged: (v) {
              s.settings.subfolderPerBook = v ?? true;
              s.touch();
            },
            title: Text(l.subfolderPerBook),
            subtitle: Text(l.subfolderPerBookSubtitle),
          ),
          Row(
            children: [
              Text(l.mp3Quality),
              const SizedBox(width: 8),
              DropdownButton<String>(
                value: s.settings.bitrate,
                items: [
                  DropdownMenuItem(value: '64k', child: Text(l.bitrateRecommended(64))),
                  DropdownMenuItem(value: '96k', child: Text(l.bitrate(96))),
                  DropdownMenuItem(value: '128k', child: Text(l.bitrate(128))),
                ],
                onChanged: (v) {
                  s.settings.bitrate = v ?? '64k';
                  s.touch();
                },
              ),
            ],
          ),
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            value: s.settings.overwrite,
            onChanged: (v) {
              s.settings.overwrite = v ?? false;
              s.touch();
            },
            title: Text(l.overwriteTitle),
            subtitle: Text(l.overwriteSubtitle),
          ),
          CheckboxListTile(
            key: const Key('exportImages'),
            contentPadding: EdgeInsets.zero,
            value: s.settings.exportImages,
            onChanged: (v) {
              s.settings.exportImages = v ?? true;
              s.touch();
            },
            title: Text(l.exportImagesTitle),
            subtitle: Text(l.exportImagesSubtitle),
          ),
          if (s.metadata != null)
            Tooltip(
              message: l.destinationTooltip,
              child: Row(
                children: [
                  Icon(Icons.folder_open, size: 18, color: Theme.of(context).colorScheme.primary),
                  const SizedBox(width: 6),
                  Expanded(
                    child: SelectableText(
                      l.destination(s.bookOutputDir),
                      key: const Key('destinationPath'),
                      style: Theme.of(context).textTheme.bodyMedium?.copyWith(fontWeight: FontWeight.w600),
                    ),
                  ),
                ],
              ),
            ),
          const SizedBox(height: 12),
          FilledButton.icon(
            onPressed: s.metadata == null || voiceValue == null || s.selectedChapters.isEmpty ? null : _startConversion,
            icon: const Icon(Icons.audiotrack),
            label: Text(l.startConversion(s.selectedChapters.length)),
          ),
        ]),
      ],
    );
  }
}
