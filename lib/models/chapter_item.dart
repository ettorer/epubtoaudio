class ChapterItem {
  ChapterItem({
    required this.id,
    required this.title,
    required this.paragraphs,
    this.selected = true,
    this.flags = const [],
    this.source = '',
  });

  final String id;
  String title;
  List<String> paragraphs;
  bool selected;
  List<String> flags;
  String source;

  int get wordCount => paragraphs.fold(0, (n, p) => n + p.split(RegExp(r'\s+')).where((w) => w.isNotEmpty).length);
  int get charCount => paragraphs.fold(0, (n, p) => n + p.length);

  String preview([int maxChars = 300]) {
    final text = paragraphs.join(' ');
    return text.length <= maxChars ? text : '${text.substring(0, maxChars)}…';
  }

  ChapterItem copy() => ChapterItem(
        id: id,
        title: title,
        paragraphs: List.of(paragraphs),
        selected: selected,
        flags: List.of(flags),
        source: source,
      );

  factory ChapterItem.fromJson(Map<String, dynamic> j) => ChapterItem(
        id: j['id'] as String,
        title: j['title'] as String,
        paragraphs: List<String>.from(j['paragraphs'] as List),
        selected: j['selected'] as bool? ?? true,
        flags: List<String>.from(j['flags'] as List? ?? const []),
        source: j['source'] as String? ?? '',
      );

}
