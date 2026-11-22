import 'package:material_ui/material_ui.dart';

import '../l10n/app_localizations.dart';
import '../services/app_state.dart';

/// UI-language dropdown (endonyms, so each language is recognisable whatever the current UI language).
class UiLanguageDropdown extends StatelessWidget {
  const UiLanguageDropdown({super.key, required this.state});
  final AppState state;

  static const names = {'it': 'Italiano', 'en': 'English'};

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: AppLocalizations.of(context).uiLanguage,
      child: DropdownButtonHideUnderline(
        child: DropdownButton<String>(
          value: state.uiLanguage,
          icon: const Icon(Icons.arrow_drop_down),
          selectedItemBuilder: (context) => [
            for (final code in AppState.supportedUiLanguages)
              Row(
                children: [const Icon(Icons.language, size: 20), const SizedBox(width: 6), Text(names[code] ?? code)],
              ),
          ],
          items: [
            for (final code in AppState.supportedUiLanguages)
              DropdownMenuItem(value: code, child: Text(names[code] ?? code)),
          ],
          onChanged: (v) => v == null ? null : state.setUiLanguage(v),
        ),
      ),
    );
  }
}
