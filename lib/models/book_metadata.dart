class BookMetadata {
  BookMetadata({
    this.title = '',
    this.author = '',
    this.language = '',
    this.year = '',
    this.genre = 'Audiobook',
    this.epubCoverPath,
    this.customCoverPath,
  });

  String title;
  String author;
  /// dc:language from the OPF, as declared (may be empty). Display only.
  String language;
  String year;
  String genre;

  /// Cover extracted from the EPUB (may be null).
  String? epubCoverPath;

  /// Cover chosen by the user with "Scegli copertina" (overrides the EPUB one).
  String? customCoverPath;

  String? get effectiveCover => customCoverPath ?? epubCoverPath;

  factory BookMetadata.fromJson(Map<String, dynamic> j) => BookMetadata(
        title: (j['title'] ?? '') as String,
        author: (j['author'] ?? '') as String,
        language: (j['language'] ?? '') as String,
        year: (j['year'] ?? '') as String,
        epubCoverPath: j['cover_path'] as String?,
      );

  Map<String, dynamic> toWorkerJson() => {
        'title': title,
        'author': author,
        'year': year,
        'genre': genre.isEmpty ? 'Audiobook' : genre,
        'language': language,
      };
}
