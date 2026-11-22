import 'dart:io';

import 'package:path/path.dart' as p;
import 'package:shared_preferences/shared_preferences.dart';

import 'platform_paths.dart';

/// Persistent app settings (shared_preferences).
class SettingsStore {
  SettingsStore._(this._prefs);
  final SharedPreferences _prefs;

  static Future<SettingsStore> load() async => SettingsStore._(await SharedPreferences.getInstance());

  static String get defaultPython => PlatformPaths.defaultPython;
  static String get defaultPiperModelsDir => PlatformPaths.defaultPiperModelsDir;
  static String get defaultOutputDir => PlatformPaths.defaultOutputDir;

  /// The worker ships inside the app bundle as Flutter assets; fall back to the source tree (flutter run).
  static String get defaultWorkerScript {
    final env = Platform.environment['EPUB_TO_AUDIO_WORKER'];
    final candidates = [
      if (env != null && env.isNotEmpty) env,
      ...PlatformPaths.bundledWorkerCandidates(),
      p.join(Directory.current.path, 'worker', 'main.py'),
    ];
    return candidates.firstWhere((c) => File(c).existsSync(), orElse: () => candidates.last);
  }

  String _str(String k, String def) {
    final v = _prefs.getString(k);
    return (v == null || v.isEmpty) ? def : v;
  }

  String get pythonPath => _str('python_path', defaultPython);
  set pythonPath(String v) => _prefs.setString('python_path', v);

  /// Empty = automatic (bundled worker).
  String get workerScriptOverride => _prefs.getString('worker_script') ?? '';
  set workerScriptOverride(String v) => _prefs.setString('worker_script', v);
  String get workerScript => workerScriptOverride.isNotEmpty ? workerScriptOverride : defaultWorkerScript;

  String get piperModelsDir => _str('piper_models_dir', defaultPiperModelsDir);
  set piperModelsDir(String v) => _prefs.setString('piper_models_dir', v);

  String get outputDir => _str('output_dir', defaultOutputDir);
  set outputDir(String v) => _prefs.setString('output_dir', v);

  String get engine => _str('engine', 'kokoro');
  set engine(String v) => _prefs.setString('engine', v);

  String voiceFor(String engine) => _str('voice_$engine', engine == 'kokoro' ? 'if_sara' : 'it_IT-paola-medium');
  void setVoiceFor(String engine, String voice) => _prefs.setString('voice_$engine', voice);

  double get speed => _prefs.getDouble('speed') ?? 1.0;
  set speed(double v) => _prefs.setDouble('speed', v);

  String get bitrate => _str('bitrate', '64k');
  set bitrate(String v) => _prefs.setString('bitrate', v);

  bool get overwrite => _prefs.getBool('overwrite') ?? false;
  set overwrite(bool v) => _prefs.setBool('overwrite', v);

  /// Export chapter images + SYLT/USLT sync tags + JSON sidecar (default on).
  bool get exportImages => _prefs.getBool('export_images') ?? true;
  set exportImages(bool v) => _prefs.setBool('export_images', v);

  /// UI language: 'it' (default) or 'en'.
  String get uiLanguage => _str('ui_language', 'it');
  set uiLanguage(String v) => _prefs.setString('ui_language', v);

  bool get subfolderPerBook => _prefs.getBool('subfolder_per_book') ?? true;
  set subfolderPerBook(bool v) => _prefs.setBool('subfolder_per_book', v);
}
