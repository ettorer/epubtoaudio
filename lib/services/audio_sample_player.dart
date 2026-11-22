import 'dart:async';

import 'package:audioplayers/audioplayers.dart';

/// In-app playback of generated samples (audioplayers -> GStreamer on Linux).
class AudioSamplePlayer {
  AudioPlayer? _p;
  AudioPlayer get _player => _p ??= AudioPlayer(); // created lazily (needs the platform binding)

  Stream<bool> get playing => _player.onPlayerStateChanged.map((s) => s == PlayerState.playing);

  Future<void> play(String path) async {
    await _player.stop();
    await _player.play(DeviceFileSource(path));
  }

  Future<void> stop() => _player.stop();

  Future<void> dispose() async => _p?.dispose();
}
