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
