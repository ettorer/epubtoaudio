import 'package:epub_to_audio/l10n/app_localizations.dart';
import 'package:epub_to_audio/main.dart';
import 'package:epub_to_audio/services/app_state.dart';
import 'package:epub_to_audio/services/settings_store.dart';
import 'package:epub_to_audio/services/ui_text.dart';
import 'package:epub_to_audio/services/worker_process_client.dart';
import 'package:flutter/widgets.dart';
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
}
