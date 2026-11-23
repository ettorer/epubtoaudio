import 'package:epub_to_audio/l10n/app_localizations.dart';
import 'package:epub_to_audio/main.dart';
import 'package:epub_to_audio/models/chapter_item.dart';
import 'package:epub_to_audio/screens/chapter_review_screen.dart';
import 'package:epub_to_audio/services/app_state.dart';
import 'package:epub_to_audio/services/settings_store.dart';
import 'package:epub_to_audio/services/ui_text.dart';
import 'package:epub_to_audio/services/worker_process_client.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('both ARB locales are generated', () {
    expect(AppLocalizations.supportedLocales.map((l) => l.languageCode).toSet(), {'it', 'en'});
  });

  test('worker error codes, plurals and book language are localized', () async {
    final it = await AppLocalizations.delegate.load(const Locale('it'));
    final en = await AppLocalizations.delegate.load(const Locale('en'));
    final e = WorkerException('piper_model_missing', 'raw', params: {'voice': 'it_IT-x', 'dir': '/m'}, isSetup: true);
    expect(describeError(it, e), contains("Modello Piper 'it_IT-x' non trovato in /m"));
    expect(describeError(en, e), contains("Piper model 'it_IT-x' not found in /m"));
    expect(describeError(en, WorkerException('something_new', 'raw msg')), 'Worker error: raw msg');
    expect(it.wordsCount(1), '1 parola');
    expect(en.wordsCount(3), '3 words');
    expect(it.startConversion(2), 'Avvia conversione (2 capitoli)');
    expect(bookLanguageLabel(it, 'it'), 'it (italiano)');
    expect(bookLanguageLabel(en, 'it-IT'), 'it-IT (Italian)');
    expect(bookLanguageLabel(en, 'UND'), 'UND (undetermined)');
    expect(bookLanguageLabel(en, 'xx'), 'xx');
    expect(bookLanguageLabel(it, ''), "non indicata nell'EPUB");
    expect(chapterFlagLabel(en, 'molto-breve'), 'very short');
    expect(bookLanguageLabel(it, 'eo'), 'eo (esperanto)');
    expect(bookLanguageLabel(en, 'eo'), 'eo (Esperanto)');
    final rl = WorkerException('reading_language_unsupported', 'raw', params: {'language': 'eo', 'engine': 'kokoro'});
    expect(describeError(it, rl), contains("l'esperanto richiede Piper"));
    expect(describeError(en, rl), contains('Esperanto needs Piper'));
    expect([it.readingLanguage, en.readingLanguage], ['Lingua di lettura', 'Reading language']);
  });

  testWidgets('UI language switches live and is persisted', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final settings = await SettingsStore.load();
    final state = AppState(settings);
    tester.view.physicalSize = const Size(900, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    await tester.pumpWidget(EpubToAudioApp(state: state));
    await tester.pumpAndSettle();
    expect(find.text('Apri EPUB…'), findsOneWidget);
    expect(find.text('Genera campione'), findsOneWidget);

    state.setUiLanguage('en');
    await tester.pumpAndSettle();
    expect(find.text('Open EPUB…'), findsOneWidget);
    expect(find.text('Generate sample'), findsOneWidget);
    expect(find.text('Apri EPUB…'), findsNothing);
    expect(settings.uiLanguage, 'en');
  });

  testWidgets('chapter review: whole text is one selectable text, Copy all, undo button', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final state = AppState(await SettingsStore.load());
    state.chapters = [
      ChapterItem(id: 'a', title: 'Uno', paragraphs: ['Primo paragrafo.', 'Secondo paragrafo.']),
      ChapterItem(id: 'b', title: 'Due', paragraphs: ['Terzo.']),
    ];
    String? copied;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'] as String;
      return null;
    });
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(MaterialApp(
      locale: const Locale('en'),
      localizationsDelegates: const [AppLocalizations.delegate, ...GlobalMaterialLocalizations.delegates],
      supportedLocales: AppLocalizations.supportedLocales,
      home: ChapterReviewScreen(state: state),
    ));
    expect(tester.widget<TextButton>(find.byKey(const Key('undoButton'))).onPressed, isNull);
    await tester.tap(find.byTooltip('Merge with next').first);
    await tester.pumpAndSettle();
    expect(state.chapters.length, 1);
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyZ);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    expect(state.chapters.length, 2, reason: 'Ctrl+Z undoes the merge');
    expect(find.text('Undone: merge chapters'), findsOneWidget);

    await tester.tap(find.byTooltip('Preview text').first);
    await tester.pumpAndSettle();
    final text = tester.widget<SelectableText>(find.byKey(const Key('chapterText')));
    expect(text.data, 'Primo paragrafo.\n\nSecondo paragrafo.');
    expect(find.byType(SelectableText), findsOneWidget);
    await tester.tap(find.text('Copy all'));
    await tester.pumpAndSettle();
    expect(copied, 'Primo paragrafo.\n\nSecondo paragrafo.');
  });
}
