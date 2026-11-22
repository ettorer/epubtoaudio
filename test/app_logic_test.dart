import 'package:epub_to_audio/models/book_metadata.dart';
import 'package:epub_to_audio/models/chapter_item.dart';
import 'package:epub_to_audio/services/app_state.dart';
import 'package:epub_to_audio/services/settings_store.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

ChapterItem ch(String id, String title, List<String> paras, {bool sel = true}) =>
    ChapterItem(id: id, title: title, paragraphs: paras, selected: sel);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  test('sanitizeFileName keeps accents and strips invalid chars', () {
    expect(
      sanitizeFileName('Capitolo 1: L\'età  dell\'oro / "prima" parte?'),
      'Capitolo 1 L\'età dell\'oro prima parte',
    );
    expect(sanitizeFileName('  ...  '), 'Capitolo');
    expect(sanitizeFileName('Fine. '), 'Fine');
    expect(sanitizeFileName('CON'), '_CON');
  });

  group('AppState chapter editing', () {
    late AppState s;
    setUp(() async {
      SharedPreferences.setMockInitialValues({'output_dir': '/tmp/out'});
      s = AppState(await SettingsStore.load());
      s.metadata = BookMetadata(title: 'Il Libro: prova', author: 'Autore');
      s.chapters = [
        ch('a', 'Copertina', ['x'], sel: false),
        ch('b', 'Uno', ['p1', 'p2', 'p3']),
        ch('c', 'Due', ['q1']),
      ];
    });

    test('merge, split, reorder', () {
      s.mergeWithNext(1);
      expect(s.chapters.map((c) => c.title), ['Copertina', 'Uno']);
      expect(s.chapters[1].paragraphs, ['p1', 'p2', 'p3', 'q1']);
      s.split(1, 3, 'Due');
      expect(s.chapters.map((c) => c.title), ['Copertina', 'Uno', 'Due']);
      expect(s.chapters[2].paragraphs, ['q1']);
      s.reorder(2, 1);
      expect(s.chapters.map((c) => c.title), ['Copertina', 'Due', 'Uno']);
    });

    test('undo stack: merge, split, rename, reorder and selection, repeatedly', () {
      expect(s.canUndo, isFalse);
      s.mergeWithNext(1);
      s.mergeWithNext(0);
      expect(s.chapters.length, 1);
      expect(s.lastEdit, ChapterEdit.merge);
      expect(s.undo(), ChapterEdit.merge);
      expect(s.chapters.map((c) => c.title), ['Copertina', 'Uno']);
      expect(s.chapters[1].paragraphs, ['p1', 'p2', 'p3', 'q1']);
      expect(s.undo(), ChapterEdit.merge);
      expect(s.chapters.map((c) => c.title), ['Copertina', 'Uno', 'Due']);
      expect(s.chapters[1].paragraphs, ['p1', 'p2', 'p3']);
      expect(s.chapters[0].selected, isFalse);
      expect(s.undo(), isNull);

      s.split(1, 1, 'Mezzo');
      s.reorder(2, 0);
      s.setSelected(s.chapters[0], false);
      // typing a title is one undo step
      s.rename(s.chapters[1], 'C');
      s.rename(s.chapters[1], 'Co');
      s.rename(s.chapters[1], 'Cop');
      s.endRename();
      expect(s.undo(), ChapterEdit.rename);
      expect(s.chapters[1].title, 'Copertina');
      expect(s.undo(), ChapterEdit.selection);
      expect(s.chapters[0].selected, isTrue);
      expect(s.undo(), ChapterEdit.reorder);
      expect(s.undo(), ChapterEdit.split);
      expect(s.chapters.map((c) => c.title), ['Copertina', 'Uno', 'Due']);
      expect(s.canUndo, isFalse);
    });

    test('images follow their paragraphs through merge, split and undo; request carries them', () {
      s.epubPath = '/libri/x.epub';
      s.chapters[1].images = [ChapterImage(1, {'href': 'OEBPS/f1.jpg', 'caption': 'Figura 1'})];
      s.chapters[2].images = [ChapterImage(0, {'href': 'OEBPS/f2.jpg'}), ChapterImage(1, {'href': 'OEBPS/f3.jpg'})];
      s.mergeWithNext(1); // 'Uno' [p1 p2 p3] + 'Due' [q1]
      expect(s.chapters[1].images.map((i) => i.para), [1, 3, 4]);
      s.split(1, 2, 'Seconda');
      expect(s.chapters[1].images.map((i) => i.para), [1]);
      expect(s.chapters[2].images.map((i) => i.para), [1, 2]);
      s.undo();
      s.undo();
      expect(s.chapters[1].images.map((i) => i.para), [1]);
      expect(s.chapters[2].images.map((i) => i.data['href']), ['OEBPS/f2.jpg', 'OEBPS/f3.jpg']);
      final r = s.buildConvertRequest();
      expect(r['epub'], '/libri/x.epub');
      expect(r['export_images'], isTrue);
      final first = (r['chapters'] as List).first as Map;
      expect(first['images'], [
        {'href': 'OEBPS/f1.jpg', 'caption': 'Figura 1', 'para': 1},
      ]);
      expect((r['metadata'] as Map).containsKey('language'), isTrue);
    });

    test('convert request numbers only selected chapters and uses book subfolder', () {
      final r = s.buildConvertRequest();
      final chs = r['chapters'] as List;
      expect(chs.map((c) => (c as Map)['index']), [1, 2]);
      expect(chs.map((c) => (c as Map)['title']), ['Uno', 'Due']);
      expect(r['output_dir'], '/tmp/out/Il Libro prova');
      expect(r['bitrate'], '64k');
      expect((r['metadata'] as Map)['genre'], 'Audiobook');
    });
  });
}
