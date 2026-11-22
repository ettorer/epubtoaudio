"""Programmatic builder of small test EPUBs (EPUB 2 and 3)."""
from __future__ import annotations

import base64
import zipfile
from pathlib import Path

# 64x64 red JPEG
TINY_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAgAAAQABAAD//gAQTGF2YzYwLjMxLjEwMgD/2wBDAAgQEBMQExYWFhYWFhoYGhsbGxoaGhobGxsdHR0iIiIdHR0bGx0dICAiIiUmJSMjIiMmJigoKDAwLi44ODpFRVP/xABNAAEBAAAAAAAAAAAAAAAAAAAABgEBAQEAAAAAAAAAAAAAAAAAAAUGEAEAAAAAAAAAAAAAAAAAAAAAEQEAAAAAAAAAAAAAAAAAAAAA/8AAEQgAQABAAwEiAAIRAAMRAP/aAAwDAQACEQMRAD8AlAENvAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAH/9k=")

LOREM = ("Il vento soffiava forte sulla collina e Marco guardava il mare in silenzio, pensando a tutto "
         "quello che era successo negli ultimi giorni. ")


def para(n: int = 3) -> str:
    return LOREM * n


def xhtml(body: str, title: str = "t", body_attrs: str = "") -> str:
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="it">'
            f'<head><title>{title}</title></head><body{body_attrs}>{body}</body></html>')


def build_epub(path: Path, docs: list[tuple[str, str]], *, title="Libro di prova", author="Autore Test",
               nav: list | None = None, ncx: list | None = None, cover: bool = True, epub3: bool = True,
               nonlinear: set | None = None, extra: dict | None = None) -> Path:
    """docs: list of (href, xhtml). nav/ncx: list of (title, target, [children])."""
    nonlinear = nonlinear or set()
    manifest, spine = [], []
    for i, (href, _) in enumerate(docs):
        manifest.append(f'<item id="d{i}" href="{href}" media-type="application/xhtml+xml"/>')
        lin = ' linear="no"' if href in nonlinear else ""
        spine.append(f'<itemref idref="d{i}"{lin}/>')
    if cover:
        prop = ' properties="cover-image"' if epub3 else ""
        manifest.append(f'<item id="cover-img" href="images/cover.jpg" media-type="image/jpeg"{prop}/>')
    types = {".jpg": "image/jpeg", ".png": "image/png", ".svg": "image/svg+xml", ".gif": "image/gif"}
    for k, name in enumerate(extra or {}):
        mt = types.get(Path(name).suffix, "application/octet-stream")
        manifest.append(f'<item id="x{k}" href="{name}" media-type="{mt}"/>')
    navdoc = None
    if nav is not None:
        def lis(items):
            out = "<ol>"
            for t, target, *kids in items:
                out += f'<li><a href="{target}">{t}</a>'
                if kids and kids[0]:
                    out += lis(kids[0])
                out += "</li>"
            return out + "</ol>"
        navdoc = xhtml(f'<nav epub:type="toc"><h1>Indice</h1>{lis(nav)}</nav>', "Indice")
        manifest.append('<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>')
    ncxdoc = None
    if ncx is not None:
        cnt = [0]

        def pts(items):
            out = ""
            for t, target, *kids in items:
                cnt[0] += 1
                out += (f'<navPoint id="np{cnt[0]}" playOrder="{cnt[0]}"><navLabel><text>{t}</text></navLabel>'
                        f'<content src="{target}"/>')
                if kids and kids[0]:
                    out += pts(kids[0])
                out += "</navPoint>"
            return out
        ncxdoc = ('<?xml version="1.0" encoding="UTF-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
                  f'<head/><docTitle><text>{title}</text></docTitle><navMap>{pts(ncx)}</navMap></ncx>')
        manifest.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')
    meta_cover = '<meta name="cover" content="cover-img"/>' if cover and not epub3 else ""
    opf = (f'<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" '
           f'version="{"3.0" if epub3 else "2.0"}" unique-identifier="uid">'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
           f'<dc:identifier id="uid">test-{path.stem}</dc:identifier><dc:title>{title}</dc:title>'
           f'<dc:creator>{author}</dc:creator><dc:language>it</dc:language><dc:date>2021-05-04</dc:date>{meta_cover}</metadata>'
           f'<manifest>{"".join(manifest)}</manifest>'
           f'<spine{" toc=\"ncx\"" if ncx is not None else ""}>{"".join(spine)}</spine></package>')
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip")
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                   '</rootfiles></container>')
        z.writestr("OEBPS/content.opf", opf)
        for href, content in docs:
            z.writestr(f"OEBPS/{href}", content)
        for name, data in (extra or {}).items():
            z.writestr(f"OEBPS/{name}", data)
        if navdoc:
            z.writestr("OEBPS/nav.xhtml", navdoc)
        if ncxdoc:
            z.writestr("OEBPS/toc.ncx", ncxdoc)
        if cover:
            z.writestr("OEBPS/images/cover.jpg", TINY_JPEG)
    return path


# ------------------------------------------------------------------ fixtures

def epub3_separate_files(path: Path) -> Path:
    docs = [
        ("cover.xhtml", xhtml('<div><img src="images/cover.jpg" alt="cover"/></div>', "Copertina",
                              ' epub:type="cover"')),
        ("frontespizio.xhtml", xhtml("<h1>Libro di prova</h1><p>Autore Test</p><p>Romanzo</p>", "Frontespizio")),
        ("ch1.xhtml", xhtml(f"<h1>Capitolo 1</h1><h2>L'arrivo</h2><p>{para()}</p><p>{para()}</p>", "Cap 1")),
        ("ch2.xhtml", xhtml(f"<h1>Capitolo 2</h1><h2>La partenza</h2><p>{para()}</p><ol><li>1. primo punto</li>"
                            f"<li>2. secondo punto</li></ol><p>{para()}</p>", "Cap 2")),
        ("ringraziamenti.xhtml", xhtml(f"<h1>Ringraziamenti</h1><p>{para(2)}</p>", "Ringraziamenti")),
    ]
    nav = [("Copertina", "cover.xhtml"), ("Frontespizio", "frontespizio.xhtml"),
           ("Capitolo 1. L'arrivo", "ch1.xhtml"), ("Capitolo 2. La partenza", "ch2.xhtml"),
           ("Ringraziamenti", "ringraziamenti.xhtml")]
    return build_epub(path, docs, nav=nav)


def epub2_single_file_anchors(path: Path) -> Path:
    body = (f'<p>Copyright © 2021 Editore. Tutti i diritti riservati.</p>'
            f'<h2 id="c1">I</h2><p>{para()}</p><p>{para()}</p>'
            f'<h2 id="c2">II</h2><p>{para()}</p><blockquote><p>3</p></blockquote><p>{para()}</p>'
            f'<h2 id="c3">III</h2><p>{para()}</p>')
    docs = [("copyright.xhtml", xhtml("<p>Copyright © 2021 Editore. Tutti i diritti riservati.</p>", "Copyright")),
            ("text.xhtml", xhtml(body.split("</p>", 1)[1], "Testo"))]
    ncx = [("Copyright", "copyright.xhtml"), ("Uno", "text.xhtml#c1"), ("Due", "text.xhtml#c2"),
           ("Tre", "text.xhtml#c3")]
    return build_epub(path, docs, ncx=ncx, epub3=False)


def epub_no_toc_single_file(path: Path) -> Path:
    """No TOC; chapters inside one xhtml marked by styled paragraphs, numbers and pagebreaks;
    includes false positives (numbered list, a date line, a quote with a number)."""
    pb = lambda n: f'<span epub:type="pagebreak" id="p{n}" title="{n}"/>'  # noqa: E731
    body = (
        f'<p class="titolo">Capitolo primo</p><p>{para(4)}</p>{pb(2)}<p>{para(4)}</p>'
        f'{pb(3)}<p>Fine.</p>{pb(4)}'
        f'<p class="cap">2</p><p>{para(4)}</p>'
        f'<ol><li>1</li><li>2. Una lista che non è un capitolo</li></ol>'
        f'<p>1. Gennaio fu un mese freddo, e lo ricordo bene perché nevicava ogni giorno sulla città.</p>'
        f'<blockquote><p>3</p></blockquote>'
        f'<p>{para(4)}</p>{pb(5)}<p>Ciao.</p>{pb(6)}'
        f'<p>3. Il ritorno</p><p>{para(4)}</p>'
        f'<h3>Indice</h3><p>Capitolo primo ... 1</p>'
    )
    docs = [("cover.xhtml", xhtml('<p><img src="images/cover.jpg"/></p>', "Copertina")),
            ("libro.xhtml", xhtml(body, "Libro"))]
    return build_epub(path, docs, nav=None, ncx=None)


def epub_nested_parts(path: Path) -> Path:
    docs = [("parte1.xhtml", xhtml("<h1>Parte prima</h1>", "Parte 1")),
            ("p1c1.xhtml", xhtml(f'<h2 id="x">Capitolo 1</h2><p>{para()}</p>', "c1")),
            ("p1c2.xhtml", xhtml(f'<h2>Capitolo 2</h2><p>{para()}</p>', "c2")),
            ("parte2.xhtml", xhtml("<h1>Parte seconda</h1>", "Parte 2")),
            ("p2c3.xhtml", xhtml(f'<h2>Capitolo 3</h2><p>{para()}</p>', "c3"))]
    nav = [("Parte prima", "parte1.xhtml", [("Capitolo 1", "p1c1.xhtml#x"), ("Capitolo 2", "p1c2.xhtml")]),
           ("Parte seconda", "parte2.xhtml", [("Capitolo 3", "p2c3.xhtml")])]
    return build_epub(path, docs, nav=nav)


def epub_coarse_toc(path: Path) -> Path:
    chapters = "".join(f"<h2>Capitolo {n}</h2>" + f"<p>{para(8)}</p>" * 6 for n in range(1, 5))
    docs = [("intro.xhtml", xhtml(f"<h1>Introduzione</h1><p>{para(2)}</p>", "Intro")),
            ("body.xhtml", xhtml(chapters, "Corpo"))]
    nav = [("Introduzione", "intro.xhtml"), ("Il romanzo", "body.xhtml")]
    return build_epub(path, docs, nav=nav)


ALL = {
    "epub3_separate_files": epub3_separate_files,
    "epub2_single_file_anchors": epub2_single_file_anchors,
    "epub_no_toc_single_file": epub_no_toc_single_file,
    "epub_nested_parts": epub_nested_parts,
    "epub_coarse_toc": epub_coarse_toc,
}

if __name__ == "__main__":
    import sys
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/epub-fixtures")
    for name, fn in ALL.items():
        print(fn(out / f"{name}.epub"))


def epub_styled_titles(path: Path) -> Path:
    """Word-processor export: no TOC, no headings; chapters are bold uppercase paragraphs in a rare class,
    some numbered in words (UNO, DUE), some named; body paragraphs use another class."""
    body = '<p class="MsoNormal"><b>IAIN BANKS</b></p><p class="MsoNormal"><b>IL LIBRO</b></p>'
    for t in ("UNO", "DUE", "IL RITORNO", "TRE"):
        body += f'<p class="MsoNormal"><b><span>{t}</span></b></p>'
        body += "".join(f'<p class="MsoNormal1"><span class="calibre2">{para(2)}</span></p>' for _ in range(12))
        body += '<p class="MsoNormal1"><span>«Sì.»</span></p>'
    return build_epub(path, [("libro_split_000.htm", xhtml(body, "IAINBANKS"))], nav=None, cover=False)


ALL["epub_styled_titles"] = epub_styled_titles


def _html_index(items, depth=0) -> str:
    """Nested <ul> of links, like a publisher's "Indice" page at the end of the book."""
    out = "<ul>"
    for t, target, *kids in items:
        out += f'<li><a href="{target}">{t}</a>'
        if kids and kids[0]:
            out += _html_index(kids[0], depth + 1)
        out += "</li>"
    return out + "</ul>"


def epub_granular_toc_with_html_index(path: Path) -> Path:
    """Kahneman pattern: one file per chapter, each with anchored <h3> sections; the NCX and the
    in-book "Indice" (last spine document) both list every section, so the TOC is far too granular."""
    sec_names = ["Origini", "Conflitto", "Illusioni", "A proposito di tutto"]
    docs = [("intro.xhtml", xhtml(f'<h1 id="chapter">Introduzione</h1><p>{para(4)}</p>'
                                  + "".join(f'<h3 id="i{k}">{n}</h3><p>{para(4)}</p>'
                                            for k, n in enumerate(sec_names[:2])), "Introduzione")),
            ("parte1.xhtml", xhtml('<h1 id="divider">Parte prima - I due sistemi</h1>', "Parte prima"))]
    ncx = [("Introduzione", "intro.xhtml#chapter", [(n, f"intro.xhtml#i{k}") for k, n in enumerate(sec_names[:2])])]
    part = []
    for c, ct in enumerate(["I. I personaggi", "II. Attenzione e sforzo", "III. Il controllore pigro"], 1):
        body = f'<h2 id="chapter">{ct}</h2><p>{para(3)}</p>'
        kids = []
        for k, n in enumerate(sec_names):
            body += f'<h3 id="ch{c}{k}">{n}</h3>' + f"<p>{para(8)}</p>" * 6
            kids.append((n, f"cap{c}.xhtml#ch{c}{k}"))
        docs.append((f"cap{c}.xhtml", xhtml(body, ct)))
        part.append((ct, f"cap{c}.xhtml#chapter", kids))
    ncx.append(("Parte prima - I due sistemi", "parte1.xhtml#divider", part))
    docs.append(("conclusioni.xhtml", xhtml(f'<h1 id="chapter">Conclusioni</h1><p>{para(6)}</p>', "Conclusioni")))
    ncx.append(("Conclusioni", "conclusioni.xhtml#chapter"))
    docs.append(("indice.xhtml", xhtml('<div><h1>Indice</h1></div><div>' + _html_index(ncx) + "</div>", "Indice")))
    return build_epub(path, docs, ncx=ncx, epub3=False)


def epub_html_index_beats_per_file_ncx(path: Path) -> Path:
    """Calibre-split book: the NCX has one entry per split file (cutting chapters in half), the chapter
    titles are plain paragraphs, and only the in-book "Sommario" page knows the real chapters."""
    titles = ["La partenza", "Il viaggio", "L'arrivo"]
    docs, ncx = [], []
    for f in range(6):
        body = ""
        if f % 2 == 0:
            body += f'<p class="t" id="c{f // 2}">{titles[f // 2]}</p>'
        body += f"<p>{para(6)}</p>" * 4
        docs.append((f"text_split_{f:03d}.xhtml", xhtml(body, "Libro")))
        ncx.append((f"Sezione {f + 1}", f"text_split_{f:03d}.xhtml"))
    index = "".join(f'<p><a href="text_split_{2 * k:03d}.xhtml#c{k}">{t}</a></p>' for k, t in enumerate(titles))
    docs.insert(0, ("sommario.xhtml", xhtml(f"<h2>Sommario</h2>{index}", "Sommario")))
    return build_epub(path, docs, ncx=ncx, epub3=False)


ALL["epub_granular_toc_with_html_index"] = epub_granular_toc_with_html_index
ALL["epub_html_index_beats_per_file_ncx"] = epub_html_index_beats_per_file_ncx


def tiny_png(w: int = 200, h: int = 120) -> bytes:
    import struct
    import zlib

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\x80\x40\x20" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


TINY_SVG = (b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" width="120" height="80">'
            b'<rect width="120" height="80" fill="#3366cc"/></svg>')


def epub_with_images(path: Path) -> Path:
    """Cover (excluded) + figures in chapters 1 and 2, none in chapter 3:
    ch1: JPEG figure with <figcaption> after paragraph 2, SVG at the very end; ch2: PNG + caption paragraph
    right after the heading; also a logo in the colophon."""
    docs = [("cover.xhtml", xhtml('<div><img src="images/cover.jpg" alt="cover"/></div>', "Copertina")),
            ("c1.xhtml", xhtml(f"<h1>Capitolo 1</h1><p>{para(2)}</p><p>{para(3)}</p>"
                               '<figure><img src="images/fig1.jpg" alt="Grafico"/><figcaption>Figura 1.1. Un grafico.'
                               f"</figcaption></figure><p>{para(2)}</p><p>{para(1)}</p>"
                               '<div><img src="images/schema.svg" alt=""/></div>', "c1")),
            ("c2.xhtml", xhtml('<h1>Capitolo 2</h1><div class="caption"><p><img src="images/fig2.png" alt="Images"/></p>'
                               f'<p class="figcaption">Figura 2.1.</p></div><p>{para(4)}</p>', "c2")),
            ("c3.xhtml", xhtml(f"<h1>Capitolo 3</h1><p>{para(3)}</p>", "c3")),
            ("colophon.xhtml", xhtml('<h1>Colophon</h1><p>Stampato da noi.</p><p><img src="images/editore_logo.png"/></p>',
                                     "Colophon"))]
    extra = {"images/fig1.jpg": TINY_JPEG, "images/schema.svg": TINY_SVG, "images/fig2.png": tiny_png(),
             "images/editore_logo.png": tiny_png(300, 40)}
    nav = [("Copertina", "cover.xhtml"), ("Capitolo 1", "c1.xhtml"), ("Capitolo 2", "c2.xhtml"),
           ("Capitolo 3", "c3.xhtml"), ("Colophon", "colophon.xhtml")]
    return build_epub(path, docs, nav=nav, extra=extra)


ALL["epub_with_images"] = epub_with_images
