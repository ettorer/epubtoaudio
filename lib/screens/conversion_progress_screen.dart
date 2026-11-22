import 'dart:async';

import 'package:intl/intl.dart' show NumberFormat;
import 'package:path/path.dart' as p;

import 'package:material_ui/material_ui.dart';

import '../l10n/app_localizations.dart';
import '../models/conversion_progress.dart';
import '../services/app_state.dart';
import '../services/platform_paths.dart';
import '../services/ui_text.dart';
import '../services/worker_process_client.dart';

class ConversionProgressScreen extends StatefulWidget {
  const ConversionProgressScreen({super.key, required this.state});
  final AppState state;

  @override
  State<ConversionProgressScreen> createState() => _ConversionProgressScreenState();
}

enum _Status { running, cancelling, done, cancelled, error }

class _ConversionProgressScreenState extends State<ConversionProgressScreen> {
  AppState get s => widget.state;
  WorkerJob? _job;
  StreamSubscription? _sub;
  ConversionProgress _p = const ConversionProgress();
  _Status _status = _Status.running;
  Object? _error;
  final List<({bool skipped, String name})> _done = [];
  final Stopwatch _clock = Stopwatch();
  Timer? _ticker;
  late final String _outDir = s.bookOutputDir;
  late final int _total = s.selectedChapters.length;

  @override
  void initState() {
    super.initState();
    _clock.start();
    _ticker = Timer.periodic(const Duration(seconds: 1), (_) => setState(() {}));
    _start();
  }

  Future<void> _start() async {
    try {
      final job = await s.startConversion();
      _job = job;
      _sub = job.events.listen((ev) {
        setState(() {
          switch (ev['event']) {
            case 'progress':
              _p = ConversionProgress.fromEvent(ev);
              if ((_p.stage == 'chapter_done' || _p.stage == 'skipped') && _p.file != null) {
                _done.add((skipped: _p.stage == 'skipped', name: p.basename(_p.file!)));
              }
            case 'result':
              _status = _Status.done;
              _p = ConversionProgress(
                stage: 'done',
                chapter: _total,
                totalChapters: _total,
                overall: 1,
                elapsedSeconds: _p.elapsedSeconds,
              );
              _finish();
            case 'cancelled':
              _status = _Status.cancelled;
              _finish();
            case 'error':
              _status = _Status.error;
              _error = WorkerException.fromEvent(ev);
              _finish();
          }
        });
      });
    } catch (e) {
      setState(() {
        _status = _Status.error;
        _error = e;
      });
      _finish();
    }
  }

  void _finish() {
    _clock.stop();
    _ticker?.cancel();
  }

  Future<void> _cancel() async {
    final job = _job;
    if (job == null) return;
    setState(() => _status = _Status.cancelling);
    try {
      await s.worker.cancel(job.id);
    } catch (_) {}
  }

  @override
  void dispose() {
    _ticker?.cancel();
    _sub?.cancel();
    super.dispose();
  }

  String _fmt(Duration d) =>
      '${d.inHours.toString().padLeft(2, '0')}:${(d.inMinutes % 60).toString().padLeft(2, '0')}:${(d.inSeconds % 60).toString().padLeft(2, '0')}';

  bool get _running => _status == _Status.running || _status == _Status.cancelling;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    final l = AppLocalizations.of(context);
    final elapsed = _clock.elapsed;
    Duration? eta;
    if (_running && _p.overall > 0.02) {
      eta = Duration(seconds: (elapsed.inSeconds * (1 - _p.overall) / _p.overall).round());
    }
    final chapterFraction = _p.chunks > 0 ? _p.chunk / _p.chunks : 0.0;
    return PopScope(
      canPop: !_running,
      child: Scaffold(
        appBar: AppBar(title: Text(l.progressTitle), automaticallyImplyLeading: !_running),
        body: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(switch (_status) {
                _Status.running => _p.chapter == 0 ? l.statusStarting : l.statusChapterOf(_p.chapter, _p.totalChapters),
                _Status.cancelling => l.statusCancelling,
                _Status.done => l.statusDone,
                _Status.cancelled => l.statusCancelled,
                _Status.error => l.statusError,
              }, style: t.headlineSmall),
              const SizedBox(height: 4),
              if (_running && _p.chapterTitle.isNotEmpty) Text(_p.chapterTitle, style: t.titleMedium),
              const SizedBox(height: 16),
              if (_running) ...[
                Text(
                  _p.stage == 'encode'
                      ? l.encodingMp3
                      : _p.chunks > 0
                      ? l.blockOf(_p.chunk, _p.chunks)
                      : '',
                ),
                const SizedBox(height: 4),
                LinearProgressIndicator(value: _p.stage == 'encode' ? null : chapterFraction),
                const SizedBox(height: 20),
              ],
              Text(
                l.overallPercent(
                  NumberFormat.decimalPatternDigits(locale: l.localeName, decimalDigits: 1).format(_p.overall * 100),
                ),
              ),
              const SizedBox(height: 4),
              LinearProgressIndicator(value: _p.overall, minHeight: 10),
              const SizedBox(height: 12),
              Text('${l.elapsedTime(_fmt(elapsed))}${eta != null ? '   ·   ${l.remainingTime(_fmt(eta))}' : ''}'),
              const SizedBox(height: 8),
              Text(l.folderPath(_outDir), style: t.bodySmall),
              if (_error != null) ...[
                const SizedBox(height: 12),
                SelectableText(describeError(l, _error!), style: TextStyle(color: Theme.of(context).colorScheme.error)),
              ],
              const SizedBox(height: 16),
              Text(l.filesHeader, style: t.titleSmall),
              Expanded(
                child: Card(
                  child: ListView(
                    padding: const EdgeInsets.all(8),
                    children: [for (final f in _done) Text(f.skipped ? l.fileSkipped(f.name) : l.fileCreated(f.name))],
                  ),
                ),
              ),
              const SizedBox(height: 12),
              Row(
                mainAxisAlignment: MainAxisAlignment.end,
                children: [
                  if (!_running)
                    OutlinedButton.icon(
                      onPressed: () => PlatformPaths.openFolder(_outDir),
                      icon: const Icon(Icons.folder_open),
                      label: Text(l.openFolder),
                    ),
                  const SizedBox(width: 12),
                  if (_running)
                    FilledButton.icon(
                      style: FilledButton.styleFrom(backgroundColor: Theme.of(context).colorScheme.error),
                      onPressed: _status == _Status.cancelling ? null : _cancel,
                      icon: const Icon(Icons.cancel),
                      label: Text(l.actionCancel),
                    )
                  else
                    FilledButton(onPressed: () => Navigator.pop(context), child: Text(l.actionClose)),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
