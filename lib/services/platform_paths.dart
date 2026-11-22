import 'dart:io';

import 'package:path/path.dart' as p;

/// Per-OS defaults and helpers (Linux, Windows, macOS).
class PlatformPaths {
  static Map<String, String> get _env => Platform.environment;

  static String get home {
    if (Platform.isWindows) {
      return _env['USERPROFILE'] ?? p.join(_env['HOMEDRIVE'] ?? 'C:', _env['HOMEPATH'] ?? r'\Users\Default');
    }
    return _env['HOME'] ?? '/home/${_env['USER'] ?? ''}';
  }

  /// Python of the venv created as in the README (~/kokoro-worker/.venv).
  static String get defaultPython => Platform.isWindows
      ? p.join(home, 'kokoro-worker', '.venv', 'Scripts', 'python.exe')
      : p.join(home, 'kokoro-worker', '.venv', 'bin', 'python');

  /// Per-user application data folder for epub-to-audio.
  static String get appDataDir {
    if (Platform.isWindows) return p.join(_env['APPDATA'] ?? p.join(home, 'AppData', 'Roaming'), 'epub-to-audio');
    if (Platform.isMacOS) return p.join(home, 'Library', 'Application Support', 'epub-to-audio');
    final xdg = _env['XDG_DATA_HOME'];
    return p.join(xdg != null && xdg.isNotEmpty ? xdg : p.join(home, '.local', 'share'), 'epub-to-audio');
  }

  static String get defaultPiperModelsDir => p.join(appDataDir, 'piper-voices');

  static String get defaultOutputDir => p.join(home, 'Audiolibri');

  /// The worker ships as Flutter assets inside the app bundle:
  ///  Linux/Windows: `EXE_DIR`/data/flutter_assets/worker/main.py
  ///  macOS:         `App`.app/Contents/Frameworks/App.framework/Resources/flutter_assets/worker/main.py
  static List<String> bundledWorkerCandidates() {
    final exeDir = p.dirname(Platform.resolvedExecutable);
    return [
      p.join(exeDir, 'data', 'flutter_assets', 'worker', 'main.py'),
      p.normalize(p.join(exeDir, '..', 'Frameworks', 'App.framework', 'Resources', 'flutter_assets', 'worker', 'main.py')),
      p.normalize(p.join(exeDir, '..', 'Frameworks', 'App.framework', 'Versions', 'A', 'Resources', 'flutter_assets', 'worker',
          'main.py')),
    ];
  }

  /// Extra folders where ffmpeg / espeak-ng usually live but that are often missing from the PATH a GUI app
  /// inherits (e.g. macOS apps started from Finder do not see Homebrew's PATH).
  static List<String> extraToolDirs() {
    if (Platform.isMacOS) return ['/opt/homebrew/bin', '/usr/local/bin', '/opt/local/bin'];
    if (Platform.isWindows) {
      final pf = _env['ProgramFiles'] ?? r'C:\Program Files';
      final local = _env['LOCALAPPDATA'] ?? p.join(home, 'AppData', 'Local');
      return [
        p.join(pf, 'eSpeak NG'),
        p.join(pf, 'ffmpeg', 'bin'),
        r'C:\ffmpeg\bin',
        p.join(local, 'Microsoft', 'WinGet', 'Links'),
      ];
    }
    return ['/usr/local/bin', '/usr/bin'];
  }

  /// Environment for the Python worker: UTF-8 I/O, offline Hugging Face, PATH extended with [extraToolDirs],
  /// and on Windows PHONEMIZER_ESPEAK_LIBRARY pointing at an installed eSpeak NG (only if not set already).
  static Map<String, String> workerEnvironment() {
    final sep = Platform.isWindows ? ';' : ':';
    final pathKey = Platform.isWindows
        ? _env.keys.firstWhere((k) => k.toUpperCase() == 'PATH', orElse: () => 'Path')
        : 'PATH';
    final current = _env[pathKey] ?? '';
    final parts = current.split(sep).where((e) => e.isNotEmpty).toList();
    for (final d in extraToolDirs()) {
      if (!parts.contains(d) && Directory(d).existsSync()) parts.add(d);
    }
    final env = <String, String>{
      pathKey: parts.join(sep),
      'PYTHONUNBUFFERED': '1',
      'PYTHONDONTWRITEBYTECODE': '1',
      'PYTHONIOENCODING': 'utf-8',
      'PYTHONUTF8': '1',
      'HF_HUB_OFFLINE': '1',
    };
    if (Platform.isWindows && (_env['PHONEMIZER_ESPEAK_LIBRARY'] ?? '').isEmpty) {
      final dll = p.join(_env['ProgramFiles'] ?? r'C:\Program Files', 'eSpeak NG', 'libespeak-ng.dll');
      if (File(dll).existsSync()) env['PHONEMIZER_ESPEAK_LIBRARY'] = dll;
    }
    return env;
  }

  /// Opens a folder in the system file manager.
  static Future<void> openFolder(String dir) {
    if (Platform.isWindows) return Process.run('explorer', [dir]);
    if (Platform.isMacOS) return Process.run('open', [dir]);
    return Process.run('xdg-open', [dir]);
  }
}
