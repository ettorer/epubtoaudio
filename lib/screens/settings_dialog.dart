import 'package:file_picker/file_picker.dart';
import 'package:material_ui/material_ui.dart';

import '../l10n/app_localizations.dart';
import '../services/app_state.dart';
import '../services/settings_store.dart';

Future<void> showSettingsDialog(BuildContext context, AppState state) {
  final python = TextEditingController(text: state.settings.pythonPath);
  final script = TextEditingController(text: state.settings.workerScriptOverride);
  final piper = TextEditingController(text: state.settings.piperModelsDir);
  final l = AppLocalizations.of(context);
  return showDialog(
    context: context,
    builder: (ctx) => AlertDialog(
      title: Text(l.settingsTitle),
      content: SizedBox(
        width: 640,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            TextField(
              controller: python,
              decoration: InputDecoration(
                labelText: l.pythonLabel,
                helperText: l.defaultValue(SettingsStore.defaultPython),
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: script,
              decoration: InputDecoration(
                labelText: l.workerScriptLabel,
                helperText: l.automaticValue(SettingsStore.defaultWorkerScript),
              ),
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: piper,
                    decoration: InputDecoration(labelText: l.piperDirLabel),
                  ),
                ),
                IconButton(
                  tooltip: l.chooseFolder,
                  icon: const Icon(Icons.folder_open),
                  onPressed: () async {
                    final uri = await FilePicker.pickDirectory(
                      dialogTitle: l.piperDirDialogTitle,
                      initialDirectory: piper.text,
                    );
                    if (uri != null) piper.text = uri.toFilePath();
                  },
                ),
              ],
            ),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: Text(l.actionCancel)),
        FilledButton(
          onPressed: () async {
            Navigator.pop(ctx);
            await state.applySettings(
              python: python.text.trim(),
              script: script.text.trim(),
              piperDir: piper.text.trim(),
            );
          },
          child: Text(l.saveAndRestartWorker),
        ),
      ],
    ),
  );
}

Future<void> showWorkerLog(BuildContext context, AppState state) {
  final l = AppLocalizations.of(context);
  return showDialog(
    context: context,
    builder: (ctx) => AlertDialog(
      title: Text(l.workerLogTitle),
      content: SizedBox(
        width: 800,
        height: 480,
        child: SingleChildScrollView(
          reverse: true,
          child: SelectableText(
            state.worker.log.join('\n'),
            style: const TextStyle(fontFamily: 'monospace', fontSize: 12),
          ),
        ),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(ctx), child: Text(l.actionClose))],
    ),
  );
}
