enum TtsEngine {
  kokoro('kokoro', 'Kokoro'),
  piper('piper', 'Piper');

  const TtsEngine(this.id, this.label);
  final String id;
  final String label;

  static TtsEngine fromId(String? id) => TtsEngine.values.firstWhere((e) => e.id == id, orElse: () => TtsEngine.piper);
}

class VoiceInfo {
  const VoiceInfo({required this.id, required this.name, this.gender = '', this.quality = ''});
  final String id;
  final String name;
  final String gender;
  final String quality;

  factory VoiceInfo.fromJson(Map<String, dynamic> j) => VoiceInfo(
        id: j['id'] as String,
        name: (j['name'] ?? j['id']) as String,
        gender: (j['gender'] ?? '') as String,
        quality: (j['quality'] ?? '') as String,
      );
}

class TtsEngineConfig {
  TtsEngineConfig({this.engine = TtsEngine.piper, this.voice = 'it_IT-paola-medium', this.speed = 1.0});
  TtsEngine engine;
  String voice;
  double speed;
}
