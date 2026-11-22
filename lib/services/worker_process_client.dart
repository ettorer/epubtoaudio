import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'platform_paths.dart';

/// Error from the worker or the client. [code] + [params] are localized by the UI
/// (see lib/services/ui_text.dart); [message] is an untranslated fallback for logs.
class WorkerException implements Exception {
  WorkerException(this.code, this.message, {this.params = const {}, this.isSetup = false});
  final String code;
  final String message;
  final Map<String, String> params;

  /// True when the failure is a missing model / dependency (actionable setup problem).
  final bool isSetup;

  factory WorkerException.fromEvent(Map<String, dynamic> ev) => WorkerException(
    ev['code']?.toString() ?? 'internal',
    ev['message']?.toString() ?? '',
    params: {for (final e in ((ev['params'] as Map?) ?? const {}).entries) e.key.toString(): e.value.toString()},
    isSetup: ev['kind'] == 'setup',
  );

  @override
  String toString() => message;
}

/// Handle of a long-running request (convert): its id and the stream of events.
class WorkerJob {
  WorkerJob(this.id, this.events);
  final String id;
  final Stream<Map<String, dynamic>> events;
}

/// Spawns the Python worker once (Process.start) and talks JSON-lines over stdin/stdout.
/// The worker stays alive so loaded TTS models remain cached between requests.
class WorkerProcessClient {
  WorkerProcessClient({required this.pythonPath, required this.scriptPath});

  String pythonPath;
  String scriptPath;

  Process? _proc;
  Completer<void>? _ready;
  int _nextId = 1;
  final Map<String, StreamController<Map<String, dynamic>>> _pending = {};
  final List<String> log = [];
  final _logController = StreamController<String>.broadcast();
  Stream<String> get logStream => _logController.stream;

  bool get isRunning => _proc != null;

  void _addLog(String line) {
    log.add(line);
    if (log.length > 500) log.removeRange(0, log.length - 500);
    _logController.add(line);
  }

  Future<void> ensureStarted() async {
    if (_proc != null && _ready != null) return _ready!.future;
    if (!File(scriptPath).existsSync()) {
      throw WorkerException(
        'worker_script_missing',
        'Worker script not found: $scriptPath',
        params: {'path': scriptPath},
        isSetup: true,
      );
    }
    if (!File(pythonPath).existsSync()) {
      throw WorkerException(
        'python_missing',
        'Python interpreter not found: $pythonPath',
        params: {'path': pythonPath},
        isSetup: true,
      );
    }
    final ready = Completer<void>();
    _ready = ready;
    final Process proc;
    try {
      proc = await Process.start(
        pythonPath,
        ['-u', scriptPath],
        environment: PlatformPaths.workerEnvironment(),
      );
    } on ProcessException catch (e) {
      _ready = null;
      throw WorkerException(
        'worker_start_failed',
        'Could not start the worker: ${e.message}',
        params: {'details': e.message},
        isSetup: true,
      );
    }
    _proc = proc;
    proc.stdin.encoding = utf8; // the protocol is UTF-8 on every OS (Windows' system encoding is not)
    _addLog('[worker started: pid ${proc.pid}]');
    proc.stdout.transform(utf8.decoder).transform(const LineSplitter()).listen(_onLine);
    proc.stderr.transform(utf8.decoder).transform(const LineSplitter()).listen(_addLog);
    proc.exitCode.then((code) {
      _addLog('[worker exited: code $code]');
      if (identical(_proc, proc)) {
        _proc = null;
        _ready = null;
      }
      if (!ready.isCompleted) {
        final tail = log.reversed.take(8).toList().reversed.join('\n');
        ready.completeError(
          WorkerException(
            'worker_exited_at_start',
            'Worker exited at startup (code $code)',
            params: {'code': '$code', 'log': tail},
            isSetup: true,
          ),
        );
      }
      for (final c in _pending.values) {
        c.add({
          'event': 'error',
          'kind': 'error',
          'code': 'worker_crashed',
          'params': {'code': '$code'},
          'message': 'Worker stopped unexpectedly (code $code)',
        });
        c.close();
      }
      _pending.clear();
    });
    return ready.future.timeout(
      const Duration(seconds: 60),
      onTimeout: () {
        throw WorkerException('worker_timeout', 'Timed out waiting for the worker', isSetup: true);
      },
    );
  }

  void _onLine(String line) {
    if (line.trim().isEmpty) return;
    Map<String, dynamic> ev;
    try {
      ev = jsonDecode(line) as Map<String, dynamic>;
    } catch (_) {
      _addLog('[stdout, not JSON] $line');
      return;
    }
    final id = ev['id']?.toString();
    if (id == null) {
      if (ev['event'] == 'ready' && !(_ready?.isCompleted ?? true)) _ready!.complete();
      if (ev['event'] == 'error') _addLog('[worker] ${ev['message']}');
      return;
    }
    final c = _pending[id];
    if (c == null) return;
    c.add(ev);
    if (const {'result', 'error', 'cancelled'}.contains(ev['event'])) {
      _pending.remove(id);
      c.close();
    }
  }

  Future<WorkerJob> start(String cmd, [Map<String, dynamic> params = const {}]) async {
    await ensureStarted();
    final id = '${_nextId++}';
    final c = StreamController<Map<String, dynamic>>();
    _pending[id] = c;
    _proc!.stdin.writeln(jsonEncode({...params, 'id': id, 'cmd': cmd}));
    await _proc!.stdin.flush();
    return WorkerJob(id, c.stream);
  }

  /// Simple request/response. Throws [WorkerException] on error/cancel.
  Future<Map<String, dynamic>> request(String cmd, [Map<String, dynamic> params = const {}]) async {
    final job = await start(cmd, params);
    await for (final ev in job.events) {
      switch (ev['event']) {
        case 'result':
          return Map<String, dynamic>.from(ev['data'] as Map);
        case 'error':
          throw WorkerException.fromEvent(ev);
        case 'cancelled':
          throw WorkerException('cancelled', 'Cancelled');
      }
    }
    throw WorkerException('no_response', 'No response from the worker');
  }

  Future<void> cancel(String jobId) async {
    if (_proc == null) return;
    await request('cancel', {'target': jobId});
  }

  Future<void> restart({String? python, String? script}) async {
    await dispose();
    if (python != null) pythonPath = python;
    if (script != null) scriptPath = script;
  }

  Future<void> dispose() async {
    final p = _proc;
    if (p == null) return;
    _proc = null;
    _ready = null;
    try {
      p.stdin.writeln(jsonEncode({'id': 'x', 'cmd': 'shutdown'}));
      await p.stdin.flush();
      await p.exitCode.timeout(const Duration(seconds: 3));
    } catch (_) {
      p.kill();
    }
  }
}
