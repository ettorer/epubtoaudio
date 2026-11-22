import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../l10n/app_localizations.dart';
import '../models/chapter_item.dart';
import '../services/app_state.dart';
import '../services/ui_text.dart';

class ChapterReviewScreen extends StatefulWidget {
  const ChapterReviewScreen({super.key, required this.state});
  final AppState state;

  @override
  State<ChapterReviewScreen> createState() => _ChapterReviewScreenState();
}

class _ChapterReviewScreenState extends State<ChapterReviewScreen> {
  AppState get s => widget.state;
  AppLocalizations get l => AppLocalizations.of(context);
  final Map<String, TextEditingController> _ctrl = {};
  final FocusNode _keys = FocusNode(debugLabel: 'chapterReviewShortcuts');

  TextEditingController _controllerFor(ChapterItem c) {
    final ctrl = _ctrl.putIfAbsent(c.id, () => TextEditingController(text: c.title));
    if (ctrl.text != c.title) ctrl.text = c.title;
    return ctrl;
  }

  @override
  void dispose() {
    for (final c in _ctrl.values) {
      c.dispose();
    }
    _keys.dispose();
    super.dispose();
  }

  String _editName(ChapterEdit e) => switch (e) {
    ChapterEdit.merge => l.editMerge,
    ChapterEdit.split => l.editSplit,
    ChapterEdit.rename => l.editRename,
    ChapterEdit.reorder => l.editReorder,
    ChapterEdit.selection => l.editSelection,
  };

  void _undo() {
    final messenger = ScaffoldMessenger.of(context);
    final e = s.undo();
    messenger.hideCurrentSnackBar();
    messenger.showSnackBar(
      SnackBar(
        content: Text(e == null ? l.undoNothing : l.undoDone(_editName(e))),
        duration: const Duration(seconds: 2),
      ),
    );
  }

  /// Whole chapter as one selectable text (paragraphs separated by a blank line), so a single
  /// drag or Ctrl+A selects everything; "Copia tutto" copies it without selecting.
  Future<void> _preview(ChapterItem c) {
    final text = c.paragraphs.join('\n\n');
    final messenger = ScaffoldMessenger.of(context);
    return showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(c.title),
        content: SizedBox(
          width: 700,
          height: 500,
          child: SingleChildScrollView(child: SelectableText(text, key: const Key('chapterText'))),
        ),
        actions: [
          TextButton.icon(
            onPressed: () async {
              await Clipboard.setData(ClipboardData(text: text));
              messenger.showSnackBar(
                SnackBar(content: Text(l.copiedToClipboard), duration: const Duration(seconds: 2)),
              );
            },
            icon: const Icon(Icons.copy_all),
            label: Text(l.copyAll),
          ),
          TextButton(onPressed: () => Navigator.pop(ctx), child: Text(l.actionClose)),
        ],
      ),
    );
  }

  Future<void> _split(int index) async {
    final c = s.chapters[index];
    if (c.paragraphs.length < 2) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(l.onlyOneParagraph)));
      return;
    }
    int? at;
    final title = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setD) => AlertDialog(
          title: Text(l.splitDialogTitle(c.title)),
          content: SizedBox(
            width: 760,
            height: 520,
            child: Column(
              children: [
                Text(l.splitInstruction),
                const SizedBox(height: 8),
                Expanded(
                  child: ListView.builder(
                    itemCount: c.paragraphs.length,
                    itemBuilder: (ctx, i) {
                      final p = c.paragraphs[i];
                      return ListTile(
                        dense: true,
                        enabled: i > 0,
                        selected: at == i,
                        leading: Text('${i + 1}'),
                        title: Text(p, maxLines: 2, overflow: TextOverflow.ellipsis),
                        onTap: i == 0
                            ? null
                            : () => setD(() {
                                at = i;
                                title.text = p.length <= 100 ? p : '${c.title} (2)';
                              }),
                      );
                    },
                  ),
                ),
                TextField(
                  controller: title,
                  decoration: InputDecoration(labelText: l.newChapterTitle),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(l.actionCancel)),
            FilledButton(onPressed: at == null ? null : () => Navigator.pop(ctx, true), child: Text(l.split)),
          ],
        ),
      ),
    );
    if (ok == true && at != null) s.split(index, at!, title.text);
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: s,
      builder: (context, _) {
        final chapters = s.chapters;
        final last = s.lastEdit;
        return CallbackShortcuts(
          bindings: {
            const SingleActivator(LogicalKeyboardKey.keyZ, control: true): _undo,
            const SingleActivator(LogicalKeyboardKey.keyZ, meta: true): _undo,
          },
          child: Focus(
            focusNode: _keys,
            autofocus: true,
            child: Scaffold(
              appBar: AppBar(
                title: Text(l.reviewTitle(s.selectedChapters.length, chapters.length)),
                actions: [
                  TextButton.icon(
                    key: const Key('undoButton'),
                    onPressed: last == null ? null : _undo,
                    icon: const Icon(Icons.undo),
                    label: Tooltip(
                      message: last == null ? l.undoNothing : l.undoTooltip(_editName(last)),
                      child: Text(l.undo),
                    ),
                  ),
                  TextButton.icon(
                    onPressed: () => s.setAllSelected(true),
                    icon: const Icon(Icons.check_box),
                    label: Text(l.selectAll),
                  ),
                  TextButton.icon(
                    onPressed: () => s.setAllSelected(false),
                    icon: const Icon(Icons.check_box_outline_blank),
                    label: Text(l.selectNone),
                  ),
                  const SizedBox(width: 8),
                ],
              ),
              body: ReorderableListView.builder(
                padding: const EdgeInsets.fromLTRB(8, 8, 8, 80),
                itemCount: chapters.length,
                onReorderItem: s.reorder,
                itemBuilder: (context, i) {
                  final c = chapters[i];
                  final selectedIndex = c.selected ? s.selectedChapters.indexOf(c) + 1 : null;
                  return Card(
                    key: ValueKey(c.id),
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(4, 4, 40, 4),
                      child: Row(
                        children: [
                          Checkbox(value: c.selected, onChanged: (v) => s.setSelected(c, v ?? false)),
                          SizedBox(
                            width: 40,
                            child: Text(
                              selectedIndex == null ? '—' : selectedIndex.toString().padLeft(2, '0'),
                              style: Theme.of(context).textTheme.titleMedium,
                            ),
                          ),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                TextField(
                                  controller: _controllerFor(c),
                                  decoration: const InputDecoration(isDense: true, border: InputBorder.none),
                                  style: Theme.of(context).textTheme.titleSmall,
                                  onChanged: (v) => s.rename(c, v),
                                  onEditingComplete: s.endRename,
                                  onTapOutside: (_) => _keys.requestFocus(),
                                ),
                                Wrap(
                                  spacing: 6,
                                  crossAxisAlignment: WrapCrossAlignment.center,
                                  children: [
                                    Text(
                                      '${l.wordsCount(c.wordCount)} · ${l.paragraphsCount(c.paragraphs.length)}',
                                      style: Theme.of(context).textTheme.bodySmall,
                                    ),
                                    if (c.images.isNotEmpty)
                                      Tooltip(
                                        message: [
                                          l.imagesTooltip,
                                          for (final im in c.images)
                                            if (im.caption.isNotEmpty) '• ${im.caption}',
                                        ].join('\n'),
                                        child: Row(
                                          mainAxisSize: MainAxisSize.min,
                                          children: [
                                            Icon(
                                              Icons.image_outlined,
                                              size: 16,
                                              color: Theme.of(context).colorScheme.primary,
                                            ),
                                            const SizedBox(width: 2),
                                            Text(
                                              l.imagesCount(c.images.length),
                                              style: Theme.of(context).textTheme.bodySmall,
                                            ),
                                          ],
                                        ),
                                      ),
                                    for (final f in c.flags)
                                      Chip(
                                        label: Text(chapterFlagLabel(l, f)),
                                        visualDensity: VisualDensity.compact,
                                        labelStyle: Theme.of(context).textTheme.labelSmall,
                                      ),
                                  ],
                                ),
                                Text(
                                  c.preview(160),
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: Theme.of(context).textTheme.bodySmall,
                                ),
                              ],
                            ),
                          ),
                          IconButton(
                            tooltip: l.previewText,
                            icon: const Icon(Icons.visibility),
                            onPressed: () => _preview(c),
                          ),
                          IconButton(tooltip: l.split, icon: const Icon(Icons.call_split), onPressed: () => _split(i)),
                          IconButton(
                            tooltip: l.mergeWithNext,
                            icon: const Icon(Icons.merge),
                            onPressed: i < chapters.length - 1 ? () => s.mergeWithNext(i) : null,
                          ),
                        ],
                      ),
                    ),
                  );
                },
              ),
              floatingActionButton: FloatingActionButton.extended(
                onPressed: () => Navigator.pop(context),
                icon: const Icon(Icons.check),
                label: Text(l.done),
              ),
            ),
          ),
        );
      },
    );
  }
}
