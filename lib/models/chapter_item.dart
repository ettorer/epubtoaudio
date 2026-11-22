/// An image of the EPUB located in a chapter: it appears just before paragraph [para]
/// ([para] == paragraphs.length means at the end). The other fields (href, alt, caption, width, height,
/// decorative) come from the worker and are passed back unchanged.
class ChapterImage {
  ChapterImage(this.para, this.data);

  final int para;
  final Map<String, dynamic> data;

  String get caption => (data['caption'] ?? '') as String;
  bool get decorative => data['decorative'] == true;

  ChapterImage shifted(int delta) => ChapterImage(para + delta, data);

  Map<String, dynamic> toJson() => {...data, 'para': para};

  factory ChapterImage.fromJson(Map<String, dynamic> j) => ChapterImage((j['para'] as num?)?.toInt() ?? 0, j);
}

class ChapterItem {
  ChapterItem({
    required this.id,
    required this.title,
    required this.paragraphs,
    this.selected = true,
    this.flags = const [],
    this.source = '',
    this.images = const [],
  });

  final String id;
  String title;
  List<String> paragraphs;
  bool selected;
  List<String> flags;
  String source;
  List<ChapterImage> images;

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
    images: List.of(images),
  );

  factory ChapterItem.fromJson(Map<String, dynamic> j) => ChapterItem(
    id: j['id'] as String,
    title: j['title'] as String,
    paragraphs: List<String>.from(j['paragraphs'] as List),
    selected: j['selected'] as bool? ?? true,
    flags: List<String>.from(j['flags'] as List? ?? const []),
    source: j['source'] as String? ?? '',
    images: [
      for (final i in (j['images'] as List? ?? const [])) ChapterImage.fromJson(Map<String, dynamic>.from(i as Map)),
    ],
  );
}
