import 'package:material_ui/material_ui.dart';

import 'l10n/app_localizations.dart';
import 'screens/home_screen.dart';
import 'services/app_state.dart';
import 'services/settings_store.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final settings = await SettingsStore.load();
  final state = AppState(settings);
  runApp(EpubToAudioApp(state: state));
  state.init();
}

class EpubToAudioApp extends StatelessWidget {
  const EpubToAudioApp({super.key, required this.state});
  final AppState state;

  @override
  Widget build(BuildContext context) {
    // Rebuilds when the UI language changes, so it is applied live without restart.
    return ListenableBuilder(
      listenable: state,
      builder: (context, _) => MaterialApp(
        onGenerateTitle: (context) => AppLocalizations.of(context).appTitle,
        debugShowCheckedModeBanner: false,
        locale: Locale(state.uiLanguage),
        supportedLocales: AppLocalizations.supportedLocales,
        // material_ui ships its own Material/Cupertino/Widgets delegates.
        localizationsDelegates: const [AppLocalizations.delegate, ...GlobalMaterialLocalizations.delegates],
        theme: ThemeData(colorScheme: ColorScheme.fromSeed(seedColor: Colors.indigo), useMaterial3: true),
        darkTheme: ThemeData(
          colorScheme: ColorScheme.fromSeed(seedColor: Colors.indigo, brightness: Brightness.dark),
          useMaterial3: true,
        ),
        home: HomeScreen(state: state),
      ),
    );
  }
}
