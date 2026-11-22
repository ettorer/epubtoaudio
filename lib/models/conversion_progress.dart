class ConversionProgress {
  const ConversionProgress({
    this.stage = 'start',
    this.chapter = 0,
    this.totalChapters = 0,
    this.chapterTitle = '',
    this.chunk = 0,
    this.chunks = 0,
    this.overall = 0,
    this.elapsedSeconds = 0,
    this.file,
  });

  /// synth | encode | chapter_done | skipped
  final String stage;
  final int chapter;
  final int totalChapters;
  final String chapterTitle;
  final int chunk;
  final int chunks;
  final double overall;
  final double elapsedSeconds;
  final String? file;

  factory ConversionProgress.fromEvent(Map<String, dynamic> e) => ConversionProgress(
        stage: e['stage'] as String? ?? '',
        chapter: (e['chapter'] as num?)?.toInt() ?? 0,
        totalChapters: (e['total_chapters'] as num?)?.toInt() ?? 0,
        chapterTitle: e['chapter_title'] as String? ?? '',
        chunk: (e['chunk'] as num?)?.toInt() ?? 0,
        chunks: (e['chunks'] as num?)?.toInt() ?? 0,
        overall: (e['overall'] as num?)?.toDouble() ?? 0,
        elapsedSeconds: (e['elapsed'] as num?)?.toDouble() ?? 0,
        file: e['file'] as String?,
      );
}
