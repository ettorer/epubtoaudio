import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from epub_parser import inspect_epub  # noqa: E402
from tests import make_epub  # noqa: E402


def _titles(res, selected_only=False):
    return [c["title"] for c in res["chapters"] if c["selected"] or not selected_only]


def test_epub3_separate_files(tmp_path):
    res = inspect_epub(make_epub.epub3_separate_files(tmp_path / "a.epub"), tmp_path)
    md = res["metadata"]
    assert md["title"] == "Libro di prova" and md["author"] == "Autore Test"
    assert md["language"] == "it" and md["year"] == "2021"
    assert md["cover_path"] and Path(md["cover_path"]).read_bytes()[:2] == b"\xff\xd8"
    sel = _titles(res, True)
    assert sel == ["Capitolo 1. L'arrivo", "Capitolo 2. La partenza"]
    allt = _titles(res)
    assert "Ringraziamenti" in allt and "Frontespizio" in allt  # visible but unselected
    ch2 = next(c for c in res["chapters"] if c["title"].startswith("Capitolo 2"))
    assert any("primo punto" in p for p in ch2["paragraphs"])  # list stays inside chapter


def test_epub2_ncx_multiple_chapters_in_one_file(tmp_path):
    res = inspect_epub(make_epub.epub2_single_file_anchors(tmp_path / "b.epub"), tmp_path)
    assert res["metadata"]["cover_path"]  # meta name=cover (EPUB2)
    assert _titles(res, True) == ["Uno", "Due", "Tre"]
    copyright_ = res["chapters"][0]
    assert copyright_["title"] == "Copyright" and not copyright_["selected"]
    due = res["chapters"][2]
    assert due["paragraphs"][0] == "II" and len(due["paragraphs"]) == 4  # blockquote "3" is not a chapter


def test_no_toc_heuristics(tmp_path):
    res = inspect_epub(make_epub.epub_no_toc_single_file(tmp_path / "c.epub"), tmp_path)
    # image-only cover page has nothing to narrate -> not listed
    assert "Copertina" not in _titles(res)
    story = [c for c in res["chapters"] if c["selected"]]
    assert [c["title"] for c in story] == ["Capitolo primo", "2", "3. Il ritorno"]
    two = story[1]
    # false positives must stay inside chapter 2
    assert any(p.startswith("1. Gennaio") for p in two["paragraphs"])
    assert "3" in two["paragraphs"] and "1" in two["paragraphs"]
    assert "pagina-precedente-corta" in story[2]["signals"] or "pagina-precedente-corta" in story[1]["signals"]
    # trailing index detected but unselected
    idx = [c for c in res["chapters"] if c["title"] == "Indice"]
    assert idx and not idx[0]["selected"]


def test_nested_toc_parts(tmp_path):
    res = inspect_epub(make_epub.epub_nested_parts(tmp_path / "d.epub"), tmp_path)
    # heading-only "Parte" pages are merged into their first chapter
    assert _titles(res) == ["Parte prima - Capitolo 1", "Capitolo 2", "Parte seconda - Capitolo 3"]
    assert all(c["selected"] for c in res["chapters"])
    assert res["chapters"][0]["paragraphs"][0] == "Parte prima"


def test_coarse_toc_is_split_by_headings(tmp_path):
    res = inspect_epub(make_epub.epub_coarse_toc(tmp_path / "e.epub"), tmp_path)
    assert _titles(res) == ["Introduzione", "Capitolo 1", "Capitolo 2", "Capitolo 3", "Capitolo 4"]
    assert all(c["selected"] for c in res["chapters"])


@pytest.mark.parametrize("text,ok", [("Capitolo 12", True), ("CAPITOLO XII", True), ("Cap. 3", True),
                                     ("Parte seconda", True), ("IV", True), ("7", True),
                                     ("1984 fu un anno strano", False), ("Il ritorno", False),
                                     ("UNO", True), ("Ventitré", True), ("TRENTADUE", True), ("sei", False),
                                     ("Capitolo primo ...... 12", False)])
def test_chapter_patterns(text, ok):
    from epub_parser import _chapter_like
    assert (_chapter_like(text)[0] > 0) == ok


def test_chunk_planning():
    import importlib
    main = importlib.import_module("main")
    long = ("Questa è una frase abbastanza lunga che serve a riempire il blocco di testo. " * 20).strip()
    chunks = main.split_text(long)
    assert all(len(c) <= main.MAX_CHUNK for c in chunks) and len(chunks) > 1
    assert " ".join(chunks).split() == long.split()
    # title not repeated when the text already starts with the heading
    plan = main.plan_chunks("Capitolo 1. L'arrivo", ["Capitolo 1", "L'arrivo", "Testo."])
    assert plan[0][0] == "Capitolo 1"
    plan = main.plan_chunks("Il ritorno", ["Testo del capitolo."])
    assert plan[0][0] == "Il ritorno."


def test_styled_titles_without_toc(tmp_path):
    res = inspect_epub(make_epub.epub_styled_titles(tmp_path / "f.epub"), tmp_path)
    assert _titles(res, True) == ["UNO", "DUE", "IL RITORNO", "TRE"]
    assert not res["chapters"][0]["selected"]  # title page
    assert res["metadata"]["cover_path"] is None


def test_non_utf8_zip_names(tmp_path):
    """Zip entries written with legacy (cp1252) names must still be found."""
    import zipfile
    src = make_epub.epub2_single_file_anchors(tmp_path / "g.epub")
    dst = tmp_path / "g2.epub"
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w") as zo:
        for info in zi.infolist():
            data = zi.read(info)
            if info.filename.endswith("content.opf"):
                data = data.replace(b"text.xhtml", "testò.xhtml".encode())
            elif info.filename.endswith("toc.ncx"):
                data = data.replace(b"text.xhtml", "testò.xhtml".encode())
            name = info.filename.replace("text.xhtml", "testò.xhtml")
            zi_ = zipfile.ZipInfo(name.encode("cp1252").decode("cp437"))
            zi_.flag_bits &= ~0x800
            zo.writestr(zi_, data)
    res = inspect_epub(dst, tmp_path)
    assert _titles(res, True) == ["Uno", "Due", "Tre"]


def test_sanitize_filename_cross_platform():
    from audio_encoder import chapter_filename, sanitize_filename
    assert sanitize_filename('Capitolo 1: L\'età  dell\'oro / "prima"?') == "Capitolo 1 L'età dell'oro prima"
    assert sanitize_filename("Fine. ") == "Fine"
    assert sanitize_filename("CON") == "_CON" and sanitize_filename("nul.txt") == "_nul.txt"
    assert sanitize_filename("...") == "Capitolo"
    assert chapter_filename(3, "Ritorno") == "03 - Ritorno.mp3"


def test_granular_toc_sections_are_merged_into_chapters(tmp_path):
    res = inspect_epub(make_epub.epub_granular_toc_with_html_index(tmp_path / "k.epub"), tmp_path)
    assert _titles(res, True) == ["Introduzione", "Parte prima - I due sistemi - I. I personaggi",
                                  "II. Attenzione e sforzo", "III. Il controllore pigro", "Conclusioni"]
    chs = {c["title"]: c for c in res["chapters"]}
    # the in-book TOC page is detected, kept visible and unselected
    assert not chs["Indice"]["selected"] and "indice-html" in chs["Indice"]["flags"]
    # sections stay inside their chapter (not split again by their <h3> headings)
    assert "Conflitto" in chs["II. Attenzione e sforzo"]["paragraphs"]
    assert "toc-html" in chs["II. Attenzione e sforzo"]["signals"]  # confirmed by the in-book TOC


def test_html_index_preferred_over_per_file_ncx(tmp_path):
    res = inspect_epub(make_epub.epub_html_index_beats_per_file_ncx(tmp_path / "s.epub"), tmp_path)
    assert _titles(res, True) == ["La partenza", "Il viaggio", "L'arrivo"]
    assert all("toc-html" in c["signals"] for c in res["chapters"] if c["selected"])
    assert _titles(res)[0] == "Sommario" and not res["chapters"][0]["selected"]
