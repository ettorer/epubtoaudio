"""EPUB parsing, cleaning and multi-signal chapter detection.

Signals (weighted):
  * TOC (nav.xhtml / toc.ncx) entries mapped onto spine items + #anchors
  * spine document starts
  * headings (adaptive: the top heading level used in the book counts most)
  * Italian chapter patterns (Capitolo X, Cap. X, Parte X, standalone 1/II, "3. Titolo")
  * chapter-ish CSS classes (cap, capitolo, chapter, titolo, ...)
  * "short previous page + chapter-like start" (pagebreak markers or short previous block)
Front/back matter is flagged selected=False but kept visible for the user.
"""
from __future__ import annotations

import posixpath
import re
import statistics
import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urldefrag

import warnings

from bs4 import BeautifulSoup, NavigableString, Tag, XMLParsedAsHTMLWarning

from errors import WorkerError

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre",
              "div", "section", "article", "td", "th", "dt", "dd", "figcaption", "header", "aside"}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
DROP_TAGS = {"script", "style", "head", "nav", "img", "svg", "math", "audio", "video", "object", "iframe"}

ROMAN = r"[IVXLCDM]{1,7}"
NUMWORD = (r"(?:primo|secondo|terzo|quarto|quinto|sesto|settimo|ottavo|nono|decimo|"
           r"undicesimo|dodicesimo|tredicesimo|quattordicesimo|quindicesimo|"
           r"uno|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|prima|seconda|terza|quarta|quinta|"
           r"undici|dodici|tredici|quattordici|quindici|sedici|diciassette|diciotto|diciannove|venti|"
           r"[a-zà-ù]+esim[oa])")
RE_CHAPTER_WORD = re.compile(
    rf"^(capitolo|cap\.|parte|libro|chapter|part)\s*([0-9]{{1,3}}|{ROMAN}|{NUMWORD})\b", re.I)
RE_NAMED_SECTION = re.compile(r"^(prologo|epilogo|introduzione|prefazione|premessa|postfazione|appendice|interludio)\b", re.I)
RE_STANDALONE_NUM = re.compile(rf"^(?:[0-9]{{1,3}}|{ROMAN})\s*[\.\-–—]?$")
_UNITS = r"(?:uno|due|tr[eé]|quattro|cinque|sei|sette|otto|nove)"
_TENS = r"(?:vent|trent|quarant|cinquant|sessant|settant|ottant|novant)"
NUMBER_WORD = (r"(?:dieci|undici|dodici|tredici|quattordici|quindici|sedici|diciassette|diciotto|diciannove|cento|"
               + _TENS + r"[ai]?" + _UNITS + r"?|" + _UNITS
               + r"|primo|secondo|terzo|quarto|quinto|sesto|settimo|ottavo|nono|decimo)")
RE_STANDALONE_WORDNUM = re.compile(rf"^{NUMBER_WORD}\s*\.?$", re.I)
RE_NUM_TITLE = re.compile(rf"^(?:[0-9]{{1,3}}(?:\.[0-9]{{1,3}})*|{ROMAN})\s*[\.\):–—-]\s+\S")
RE_NUM_SPACE_TITLE = re.compile(r"^[0-9]{1,3}\s+\w")
RE_TOC_LINE = re.compile(r"(\.{3,}|…|\t)\s*\d+$")
RE_CHAPTER_CLASS = re.compile(r"(^|[\s_-])(cap|capitolo|chapter|chap|titolo|title|heading|tit|chapnum|chapter-?title|num)", re.I)

FRONT_BACK_TITLE = re.compile(
    r"^\s*(copertina|cover|frontespizio|indice|sommario|copyright|colophon|ringraziamenti|"
    r"pubblicit[aà]|note(\s|$)|note dell|titlepage|title page|contents|table of contents|"
    r"altri titoli|dello stesso autore|degli stessi autori|informazioni sul libro|il libro$|"
    r"l['’]autore|biografia|crediti|credits|licenza|catalogo|seguici|scopri|nota sull)", re.I)
FRONT_BACK_HREF = re.compile(r"(cover|copertina|toc|indice|copyright|colophon|titlepage|frontespizio|"
                             r"ringraziamenti|acknowledg|nav\.x?html|catalog|adv|pubblic)", re.I)
FRONT_BACK_EPUBTYPE = {"cover", "titlepage", "toc", "copyright-page", "colophon", "acknowledgments",
                       "index", "footnotes", "endnotes", "rearnotes", "loi", "lot", "landmarks",
                       "imprint", "imprimatur", "halftitlepage", "seriespage", "other-credits"}

RE_TOC_PAGE_TITLE = re.compile(
    r"^\s*(indice(\s+(generale|dei capitoli))?|sommario|contenuti|contents|table of contents|toc|"
    r"inhalt|inhaltsverzeichnis|table des mati[eè]res|sommaire|[ií]ndice)\s*$", re.I)
# a TOC parent whose same-file children are merged into it must not grow beyond this (≈ 1 h 15 min of audio)
MAX_COLLAPSED_CHARS = 60000

RE_DECORATIVE = re.compile(r"(logo|logotipo|marchio|ornament|fregio|separator|divider|dingbat|fleuron|colophon|"
                           r"^cover|copertina)", re.I)
RE_CAPTION_CLASS = re.compile(r"(caption|didasc|legend|figcap|didascalia)", re.I)
IMG_MARKER = "e2a-img"

NS_OPF = "http://www.idpf.org/2007/opf"


@dataclass
class Block:
    text: str
    tag: str
    classes: str
    ids: set
    doc_index: int
    href: str
    in_list: bool = False
    in_quote: bool = False
    pagebreak_before: bool = False
    bold: bool = False
    rare: bool = False
    images_before: list = field(default_factory=list)  # images located just before this block
    images_after: list = field(default_factory=list)   # images after this block (end of its document)


@dataclass
class Chapter:
    title: str
    paragraphs: list
    selected: bool = True
    flags: list = field(default_factory=list)
    source: str = ""
    signals: list = field(default_factory=list)
    # {"para": index of the paragraph the image precedes (len(paragraphs) = at the end), "href", "alt",
    #  "caption", "width", "height", "decorative"}
    images: list = field(default_factory=list)

    @property
    def char_count(self) -> int:
        return sum(len(p) for p in self.paragraphs)

    @property
    def word_count(self) -> int:
        return sum(len(p.split()) for p in self.paragraphs)

    def to_dict(self, idx: int) -> dict:
        return {
            "id": f"c{idx}",
            "title": self.title,
            "selected": self.selected,
            "flags": self.flags,
            "source": self.source,
            "signals": self.signals,
            "char_count": self.char_count,
            "word_count": self.word_count,
            "paragraphs": self.paragraphs,
            "images": self.images,
        }


@dataclass
class BookMetadata:
    title: str = ""
    author: str = ""
    language: str = ""
    year: str = ""
    publisher: str = ""
    cover_path: str | None = None

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\u00ad", "")).strip()


def _join(base_dir: str, href: str) -> str:
    href = unquote(href)
    return posixpath.normpath(posixpath.join(base_dir, href)) if base_dir else posixpath.normpath(href)


def _attr(tag: Tag, *names: str) -> str:
    for n in names:
        v = tag.get(n)
        if v:
            return " ".join(v) if isinstance(v, list) else str(v)
    return ""


def _epub_type(tag: Tag) -> str:
    return (_attr(tag, "epub:type", "type") + " " + _attr(tag, "role")).lower()


class EpubBook:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        if not self.path.is_file():
            raise WorkerError("file_not_found", f"File not found: {self.path}", path=self.path)
        try:
            self.zf = zipfile.ZipFile(self.path)
        except zipfile.BadZipFile as e:
            raise WorkerError("epub_invalid", f"Not a valid EPUB (zip) file: {e}", details=e) from e
        self.names = set(self.zf.namelist())
        self._alias: dict[str, str] = {}
        import unicodedata
        for n in self.names:
            cands = [unicodedata.normalize("NFC", n)]
            # names stored without the UTF-8 flag are decoded as cp437 by zipfile; the real
            # encoding is often UTF-8 or Windows-1252
            for enc in ("utf-8", "cp1252", "latin-1"):
                try:
                    cands.append(unicodedata.normalize("NFC", n.encode("cp437").decode(enc)))
                except (UnicodeEncodeError, UnicodeDecodeError):
                    pass
            for c in cands:
                self._alias.setdefault(c, n)
                self._alias.setdefault(c.lower(), n)
        self._parse_container()
        self._parse_opf()

    # ------------------------------------------------------------------ OPF
    def resolve(self, name: str) -> str | None:
        if name in self.names:
            return name
        import unicodedata
        nfc = unicodedata.normalize("NFC", name)
        return self._alias.get(nfc) or self._alias.get(nfc.lower())

    def has(self, name: str) -> bool:
        return self.resolve(name) is not None

    def read(self, name: str) -> bytes:
        real = self.resolve(name)
        if real is None:
            raise KeyError(name)
        return self.zf.read(real)

    def _parse_container(self) -> None:
        try:
            soup = BeautifulSoup(self.read("META-INF/container.xml"), "xml")
            self.opf_path = soup.find("rootfile")["full-path"]
        except Exception:  # noqa: BLE001
            opfs = [n for n in self.names if n.endswith(".opf")]
            if not opfs:
                raise WorkerError("epub_invalid", "Invalid EPUB: content.opf not found", details="content.opf")
            self.opf_path = opfs[0]
        self.opf_dir = posixpath.dirname(self.opf_path)

    def _parse_opf(self) -> None:
        opf = BeautifulSoup(self.read(self.opf_path), "xml")
        self.opf = opf
        self.manifest: dict[str, dict] = {}
        for it in opf.find_all("item"):
            if not it.get("href") or not it.get("id"):
                continue
            self.manifest[it["id"]] = {
                "href": _join(self.opf_dir, it["href"]),
                "media_type": it.get("media-type", ""),
                "properties": it.get("properties", ""),
            }
        self.spine: list[dict] = []
        spine = opf.find("spine")
        self.ncx_id = spine.get("toc") if spine else None
        if spine:
            for ir in spine.find_all("itemref"):
                item = self.manifest.get(ir.get("idref"))
                if item and ("html" in item["media_type"] or item["href"].lower().endswith((".xhtml", ".html", ".htm"))):
                    self.spine.append({**item, "linear": ir.get("linear", "yes") != "no"})
        self.guide: dict[str, str] = {}
        for ref in opf.find_all("reference"):
            if ref.get("href") and ref.get("type"):
                self.guide[_join(self.opf_dir, urldefrag(ref["href"])[0])] = ref["type"].lower()

    def metadata(self, cover_out_dir: str | Path | None = None) -> BookMetadata:
        md = self.opf.find("metadata")
        m = BookMetadata()
        if md is None:
            return m

        def first(name: str) -> str:
            t = md.find(name) or md.find(f"dc:{name}")
            return _norm(t.get_text()) if t else ""

        m.title = first("title")
        creators = md.find_all("creator") or md.find_all("dc:creator")
        m.author = ", ".join(_norm(c.get_text()) for c in creators if _norm(c.get_text()))
        m.language = first("language")
        m.publisher = first("publisher")
        date = first("date")
        mm = re.search(r"(1[5-9]|20)\d\d", date)
        m.year = mm.group(0) if mm else ""
        if cover_out_dir:
            m.cover_path = self.extract_cover(cover_out_dir)
        return m

    def cover_href(self) -> str | None:
        for it in self.manifest.values():
            if "cover-image" in it["properties"]:
                return it["href"]
        meta = self.opf.find("meta", attrs={"name": "cover"})
        if meta and meta.get("content") in self.manifest:
            it = self.manifest[meta["content"]]
            if it["media_type"].startswith("image/"):
                return it["href"]
        for it in self.manifest.values():
            if it["media_type"].startswith("image/") and "cover" in it["href"].lower():
                return it["href"]
        # cover page referenced from guide -> first image inside
        for href, typ in self.guide.items():
            if typ == "cover" and self.has(href):
                soup = BeautifulSoup(self.read(href), "lxml")
                img = soup.find("img") or soup.find("image")
                if img:
                    src = img.get("src") or img.get("xlink:href") or img.get("href")
                    if src:
                        return _join(posixpath.dirname(href), src)
        return None

    def extract_cover(self, out_dir: str | Path) -> str | None:
        href = self.cover_href()
        if not href:
            return None
        try:
            data = self.read(href)
        except KeyError:
            return None
        ext = Path(href).suffix.lower() or ".jpg"
        out = Path(out_dir) / f"epub_cover{ext}"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        return str(out)

    # ------------------------------------------------------------------ TOC
    def toc(self) -> list[dict]:
        """Flattened TOC entries in order: {title, href, fragment, depth}."""
        entries: list[dict] = []
        nav_item = next((i for i in self.manifest.values() if "nav" in i["properties"].split()), None)
        if nav_item and self.has(nav_item["href"]):
            soup = BeautifulSoup(self.read(nav_item["href"]), "lxml")
            navs = soup.find_all("nav")
            toc_nav = next((n for n in navs if "toc" in _epub_type(n)), navs[0] if navs else None)
            if toc_nav:
                base = posixpath.dirname(nav_item["href"])

                def walk(ol: Tag, depth: int) -> None:
                    for li in ol.find_all("li", recursive=False):
                        a = li.find(["a", "span"], recursive=False) or li.find("a")
                        if a is not None and a.name == "a" and a.get("href"):
                            href, frag = urldefrag(a["href"])
                            entries.append({"title": _norm(a.get_text(" ")), "href": _join(base, href),
                                            "fragment": frag, "depth": depth})
                        sub = li.find("ol", recursive=False)
                        if sub:
                            walk(sub, depth + 1)

                ol = toc_nav.find("ol")
                if ol:
                    walk(ol, 1)
        if entries:
            return entries
        ncx_item = self.manifest.get(self.ncx_id or "") or next(
            (i for i in self.manifest.values() if i["media_type"] == "application/x-dtbncx+xml"), None)
        if ncx_item and self.has(ncx_item["href"]):
            soup = BeautifulSoup(self.read(ncx_item["href"]), "xml")
            base = posixpath.dirname(ncx_item["href"])

            def walk_ncx(parent: Tag, depth: int) -> None:
                for np_ in parent.find_all("navPoint", recursive=False):
                    label = np_.find("navLabel")
                    content = np_.find("content")
                    if content is not None and content.get("src"):
                        href, frag = urldefrag(content["src"])
                        entries.append({"title": _norm(label.get_text(" ")) if label else "",
                                        "href": _join(base, href), "fragment": frag, "depth": depth})
                    walk_ncx(np_, depth + 1)

            nm = soup.find("navMap")
            if nm:
                walk_ncx(nm, 1)
        return entries

    # ------------------------------------------------------- in-book HTML TOC
    def html_tocs(self) -> list[dict]:
        """Spine documents that are a table of contents written as a normal page ("Indice", "Sommario",
        "Contents"...): mostly links into other spine documents. Returns
        [{"doc_index", "href", "title", "entries": [{title, href, fragment, depth}]}]."""
        nav_href = next((i["href"] for i in self.manifest.values() if "nav" in i["properties"].split()), None)
        spine_hrefs = {it["href"] for it in self.spine}
        out = []
        for di, item in enumerate(self.spine):
            if item["href"] == nav_href:
                continue  # the EPUB3 nav document is already read by toc()
            try:
                soup = BeautifulSoup(self.read(item["href"]), "lxml")
            except KeyError:
                continue
            body = soup.body or soup
            title_tag = soup.find("title")
            head = body.find(["h1", "h2", "h3"])
            titles = [_norm(t.get_text(" ")) for t in (title_tag, head) if t is not None]
            types = _epub_type(body) + " " + " ".join(_epub_type(t) for t in body.find_all(["section", "nav"]))
            named = any(RE_TOC_PAGE_TITLE.match(t) for t in titles) or "toc" in types.split() \
                or "toc" in self.guide.get(item["href"], "")
            base = posixpath.dirname(item["href"])
            entries, link_chars = [], 0
            for a in body.find_all("a", href=True):
                href, frag = urldefrag(str(a["href"]))
                if not href or "://" in href or href.startswith("mailto:"):
                    continue
                target = _join(base, href)
                text = _norm(a.get_text(" "))
                if target not in spine_hrefs or target == item["href"] or not text:
                    continue
                depth = len([p for p in a.parents if p.name in ("ul", "ol")]) or 1
                entries.append({"title": text, "href": target, "fragment": frag, "depth": depth})
                link_chars += len(text)
            total = len(_norm(body.get_text(" "))) - sum(len(t) for t in titles[1:])
            if len(entries) < 3 or len({e["href"] for e in entries}) < 3 or total <= 0:
                continue
            ratio = link_chars / total
            if (named and ratio >= 0.6) or (len(entries) >= 8 and ratio >= 0.85):
                top = min(e["depth"] for e in entries)
                for e in entries:
                    e["depth"] = e["depth"] - top + 1
                out.append({"doc_index": di, "href": item["href"], "title": titles[0] if titles else "",
                            "entries": entries})
        return out

    # --------------------------------------------------------------- images
    def _image_info(self, el: Tag, base: str, cover: str | None) -> dict | None:
        src = el.get("src") or el.get("xlink:href") or el.get("href") or ""
        src = str(src).strip()
        if not src or src.startswith("data:") or "://" in src:
            return None
        href = _join(base, urldefrag(src)[0])
        if href == cover or not self.has(href):
            return None
        alt = _norm(str(el.get("alt") or ""))
        caption = ""
        fig = el.find_parent("figure")
        if fig is not None and fig.find("figcaption") is not None:
            caption = _norm(fig.find("figcaption").get_text(" "))
        if not caption:
            container = el.find_parent(["p", "div", "figure"]) or el
            sib = container.find_next_sibling()
            if isinstance(sib, Tag) and (sib.name == "figcaption" or RE_CAPTION_CLASS.search(_attr(sib, "class"))):
                caption = _norm(sib.get_text(" "))
        if href not in self._img_sizes:
            self._img_sizes[href] = image_size(self.read(href))
        w, h = self._img_sizes[href] or (0, 0)
        # logos, ornaments, stray cover copies, tiny images; a captioned image is always a real figure
        decorative = not caption and bool(RE_DECORATIVE.search(posixpath.basename(href)) or RE_DECORATIVE.search(alt)
                                          or (w and h and max(w, h) < 64))
        return {"href": href, "alt": alt, "caption": caption[:300], "width": w, "height": h,
                "decorative": decorative}

    # --------------------------------------------------------------- blocks
    def blocks(self) -> tuple[list[Block], dict[int, dict]]:
        blocks: list[Block] = []
        docinfo: dict[int, dict] = {}
        cover = self.cover_href()
        self._img_sizes: dict[str, tuple[int, int] | None] = getattr(self, "_img_sizes", {})
        images: list[dict] = []
        for di, item in enumerate(self.spine):
            try:
                raw = self.read(item["href"])
            except KeyError:
                continue
            soup = BeautifulSoup(raw, "lxml")
            body = soup.body or soup
            types = _epub_type(body)
            first_sec = body.find(["section", "div"], recursive=False)
            if first_sec is not None:
                types += " " + _epub_type(first_sec)
            title_tag = soup.find("title")
            docinfo[di] = {"href": item["href"], "types": types, "linear": item["linear"],
                           "title": _norm(title_tag.get_text()) if title_tag else "",
                           "guide": self.guide.get(item["href"], "")}
            # images become empty marker elements (their position is kept, they add no text)
            for t in body.find_all(["img", "svg"]):
                if t.decomposed if hasattr(t, "decomposed") else False:
                    continue
                el = t if t.name == "img" else t.find("image")
                info = self._image_info(el, posixpath.dirname(item["href"]), cover) if el is not None else None
                if info is None:
                    continue
                marker = soup.new_tag(IMG_MARKER)
                marker["data-i"] = str(len(images))
                images.append(info)
                t.replace_with(marker)
            pending_imgs: list[dict] = []
            # cleaning: drop non-content and footnote markers / bodies
            for t in body.find_all(DROP_TAGS):
                t.decompose()
            for t in body.find_all(True):
                if t.decomposed if hasattr(t, "decomposed") else False:
                    continue
                et = _epub_type(t)
                if any(k in et for k in ("noteref", "footnote", "endnote", "rearnote", "doc-noteref", "doc-footnote", "doc-endnote")):
                    t.decompose()
            for sup in body.find_all("sup"):
                if sup.find("a") and re.fullmatch(r"\W*\d{1,3}\W*", sup.get_text()):
                    sup.decompose()
            pending_ids: list[str] = []
            consumed: set = set()
            pagebreak = False
            for el in body.descendants:
                if not isinstance(el, Tag):
                    continue
                if el.name == IMG_MARKER:
                    pending_imgs.append(images[int(el["data-i"])])
                    continue
                et = _epub_type(el)
                if "pagebreak" in et:
                    pagebreak = True
                    continue
                for idv in (el.get("id"), el.get("name") if el.name == "a" else None):
                    if idv and idv not in consumed:
                        pending_ids.append(idv)
                        consumed.add(idv)
                if el.name not in BLOCK_TAGS:
                    continue
                if el.find(list(BLOCK_TAGS)) is not None:
                    # container: only emit its direct text if any
                    direct = _norm(" ".join(s for s in el.find_all(string=True, recursive=False)
                                            if isinstance(s, NavigableString)))
                    if not direct:
                        continue
                    text = direct
                else:
                    text = _norm(el.get_text(" "))
                if not text:
                    continue
                ids = set(pending_ids)
                for d in el.find_all(True):
                    for idv in (d.get("id"), d.get("name") if d.name == "a" else None):
                        if idv:
                            ids.add(idv)
                            consumed.add(idv)
                pending_ids = []
                bold_txt = _norm(" ".join(t.get_text(" ") for t in el.find_all(["b", "strong"])))
                bold = el.name in ("b", "strong") or "bold" in _attr(el, "style").lower() or \
                    len(bold_txt) >= 0.9 * len(text)
                in_list = el.name == "li" or el.find_parent(["ul", "ol"]) is not None
                in_quote = el.name == "blockquote" or el.find_parent("blockquote") is not None
                blocks.append(Block(text=text, tag=el.name, classes=_attr(el, "class").lower(), ids=ids,
                                    doc_index=di, href=item["href"], in_list=in_list, in_quote=in_quote,
                                    pagebreak_before=pagebreak, bold=bold, images_before=pending_imgs))
                pending_imgs = []
                pagebreak = False
            if pending_imgs and blocks and blocks[-1].doc_index == di:
                blocks[-1].images_after.extend(pending_imgs)
                pending_imgs = []
            if not any(b.doc_index == di for b in blocks):
                # empty doc (e.g. image-only cover or photo insert): keep a placeholder for TOC mapping
                blocks.append(Block(text="", tag="empty", classes="", ids=set(pending_ids), doc_index=di,
                                    href=item["href"], images_before=pending_imgs))
        return blocks, docinfo


# ---------------------------------------------------------------- detection

def image_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) from a PNG/GIF/JPEG/WEBP header; None if unknown (e.g. SVG)."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", data[16:24])
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", data[6:10])
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            kind = data[12:16]
            if kind == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return w & 0x3FFF, h & 0x3FFF
            if kind == b"VP8L":
                b = int.from_bytes(data[21:25], "little")
                return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
            if kind == b"VP8X":
                return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
        if data[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
                    i += 1 if marker == 0xFF else 2
                    continue
                seg = struct.unpack(">H", data[i + 2:i + 4])[0]
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                i += 2 + seg
    except (struct.error, IndexError):
        pass
    return None


def _chapter_like(text: str) -> tuple[int, str]:
    """Score of a block's text looking like a chapter heading."""
    t = text.strip()
    if len(t) > 120 or RE_TOC_LINE.search(t):
        return 0, ""
    if RE_CHAPTER_WORD.match(t):
        return 5, "pattern:capitolo"
    if RE_NAMED_SECTION.match(t) and len(t) < 60:
        return 3, "pattern:sezione"
    if RE_STANDALONE_NUM.match(t):
        return 2, "pattern:numero"
    if RE_STANDALONE_WORDNUM.match(t) and (t.isupper() or t.istitle()):
        return 2, "pattern:numero-lettere"
    if RE_NUM_TITLE.match(t) and len(t) < 80 and not t.endswith((".", ",", ";", ":")):
        return 2, "pattern:num-titolo"
    return 0, ""


def score_blocks(blocks: list[Block]) -> list[tuple[int, list[str]]]:
    lengths = [len(b.text) for b in blocks if b.text]
    median_block = statistics.median(lengths) if lengths else 0
    levels = sorted({int(b.tag[1]) for b in blocks if b.tag in HEADING_TAGS and len(b.text) < 150})
    top = levels[0] if levels else None
    # page lengths from pagebreak markers
    page_len: dict[int, int] = {}
    cur, start = 0, 0
    pages = []
    for i, b in enumerate(blocks):
        if b.pagebreak_before and i:
            pages.append((start, cur))
            start, cur = i, 0
        cur += len(b.text)
    pages.append((start, cur))
    for s, ln in pages:
        page_len[s] = ln
    median_page = statistics.median([ln for _, ln in pages]) if len(pages) > 2 else 0
    from collections import Counter
    cls_count = Counter(b.classes for b in blocks if b.text)
    long_cls = Counter(b.classes for b in blocks if len(b.text) > 200)
    dominant = long_cls.most_common(1)[0][0] if long_cls else None
    n_text = sum(cls_count.values())

    def rare_class(b: Block) -> bool:
        return (dominant is not None and b.classes != dominant and len(b.text) < 80
                and cls_count[b.classes] <= max(10, 0.03 * n_text))

    out = []
    for i, b in enumerate(blocks):
        s, why = 0, []
        if not b.text:
            out.append((0, why))
            continue
        b.rare = rare_class(b)
        cl, reason = _chapter_like(b.text)
        if b.tag in HEADING_TAGS and len(b.text) < 150:
            lvl = int(b.tag[1])
            hs = 5 if lvl == top else 3 if top is not None and lvl == top + 1 else 1
            s += hs
            why.append(f"h{lvl}")
        if cl:
            s += cl
            why.append(reason)
        if (cl or b.tag in HEADING_TAGS) and RE_CHAPTER_CLASS.search(b.classes or ""):
            s += 2
            why.append("class")
        elif cl and rare_class(b):
            s += 2
            why.append("classe-rara")
        if cl and b.bold and b.tag not in HEADING_TAGS:
            s += 1
            why.append("grassetto")
        if cl and b.text.isupper() and len(b.text) <= 40 and b.tag not in HEADING_TAGS:
            s += 1
            why.append("maiuscolo")
        if s > 0 and (cl or b.tag in HEADING_TAGS):
            prev = blocks[i - 1] if i else None
            # short previous page + chapter-like start
            if b.pagebreak_before and median_page:
                prev_start = max(k for k in page_len if k < i) if any(k < i for k in page_len) else None
                if prev_start is not None and page_len[prev_start] < 0.5 * median_page and prev and not (prev.in_list or prev.in_quote):
                    s += 3
                    why.append("pagina-precedente-corta")
                else:
                    s += 1
                    why.append("inizio-pagina")
            elif prev is not None and prev.doc_index == b.doc_index and median_block and \
                    len(prev.text) < 0.5 * median_block and not (prev.in_list or prev.in_quote):
                s += 1
                why.append("blocco-precedente-corto")
            # standalone/ numbered text needs a substantial following block
            if reason in ("pattern:numero", "pattern:numero-lettere", "pattern:num-titolo") and b.tag not in HEADING_TAGS:
                nxt = blocks[i + 1] if i + 1 < len(blocks) else None
                if nxt is None or (len(nxt.text) < 40 and not (nxt.bold or nxt.rare or nxt.tag in HEADING_TAGS)):
                    s -= 2
                    why.append("-seguito-corto")
        if not cl and b.tag not in HEADING_TAGS and b.rare and b.bold and b.text.isupper() \
                and 3 <= len(b.text) <= 60 and not b.text.endswith((".", ",", ";", ":")):
            nxt = blocks[i + 1] if i + 1 < len(blocks) else None
            following = sum(len(x.text) for x in blocks[i + 1:i + 4])
            if nxt is not None and (len(nxt.text) >= 100 or following >= 150) and not _is_titleish(nxt):
                s += 5
                why.append("titolo-stilizzato")
        if b.in_list or (b.in_quote and b.tag not in HEADING_TAGS):
            s -= 5
            why.append("-lista/citazione")
        out.append((s, why))
    return out


HEADING_THRESHOLD = 5
SPLIT_THRESHOLD = 6


def _is_titleish(b: Block) -> bool:
    return bool(b.text) and len(b.text) < 120 and (b.tag in HEADING_TAGS or _chapter_like(b.text)[0] > 0
                                                    or bool(RE_CHAPTER_CLASS.search(b.classes or ""))
                                                    or (len(b.text) < 80 and (b.rare or b.bold)
                                                        and not b.text.endswith((".", ",", ";", "»", "?", "!"))))


def detect_chapters(book: EpubBook) -> list[Chapter]:
    blocks, docinfo = book.blocks()
    if not blocks:
        return []
    scores = score_blocks(blocks)
    nav_bounds, nav_collapsed = _toc_bounds(book.toc(), blocks)
    html_tocs = book.html_tocs()
    toc_docs = {t["doc_index"] for t in html_tocs}
    html_bounds: dict[int, str] = {}
    html_collapsed: set = set()
    for t in html_tocs:  # the largest in-book TOC wins (some books have a short one plus a detailed one)
        hb, hc = _toc_bounds(t["entries"], blocks)
        if len(hb) > len(html_bounds):
            html_bounds, html_collapsed = hb, hc

    # nav/ncx vs in-book TOC: prefer the in-book one when the nav is far more granular and the
    # in-book TOC covers the book
    use_html = len(html_bounds) >= 2 and (
        len(nav_bounds) < 2
        or (len(nav_bounds) >= 1.5 * len(html_bounds) and _covers_book(html_bounds, blocks, toc_docs)))
    toc_bounds, collapsed = (html_bounds, html_collapsed) if use_html else (nav_bounds, nav_collapsed)
    base_signals = ["toc", "toc-html"] if use_html else ["toc"]

    bounds: dict[int, dict] = {}
    use_toc = len(toc_bounds) >= 2
    if use_toc:
        for i, t in toc_bounds.items():
            sig = list(base_signals)
            if not use_html and i in html_bounds:
                sig.append("toc-html")  # the in-book TOC confirms this boundary
            if i in collapsed:
                sig.append("sottosezioni-unite")
            bounds[i] = {"title": t, "signals": sig}
        # split coarse TOC segments that clearly contain several chapters
        order = sorted(bounds) + [len(blocks)]
        seg_lens = [sum(len(b.text) for b in blocks[order[k]:order[k + 1]]) for k in range(len(order) - 1)]
        med = statistics.median(seg_lens) if seg_lens else 0
        for k in range(len(order) - 1):
            a, z = order[k], order[k + 1]
            if seg_lens[k] > 15000 and "sottosezioni-unite" not in bounds[a]["signals"]:
                inner = [i for i in range(a + 1, z) if scores[i][0] >= SPLIT_THRESHOLD]
                # each resulting part must be substantial (avoid splitting on sub-headings)
                cuts = [a] + inner + [z]
                parts = [sum(len(b.text) for b in blocks[cuts[j]:cuts[j + 1]]) for j in range(len(cuts) - 1)]
                if len(inner) >= 2 and min(parts[1:]) > 2000:
                    for i in inner:
                        bounds[i] = {"title": None, "signals": ["split"] + scores[i][1]}
                    if scores[a][0] >= SPLIT_THRESHOLD:
                        bounds[a] = {"title": None, "signals": ["toc", "split"] + scores[a][1]}
        # also spine docs not covered by the TOC at all become their own section
        covered_docs = {blocks[i].doc_index for i in bounds}
        first_b = min(bounds)
        for i, b in enumerate(blocks):
            if (i == 0 or blocks[i - 1].doc_index != b.doc_index) and b.doc_index not in covered_docs:
                first = next((x for x in blocks[i:i + 3] if x.text and x.doc_index == b.doc_index), None)
                di = docinfo.get(b.doc_index, {})
                # a split file starting mid-text inside a TOC chapter continues that chapter
                if use_html and i > first_b and first is not None and not _is_titleish(first) \
                        and b.doc_index not in toc_docs and di.get("linear", True) \
                        and not FRONT_BACK_HREF.search(posixpath.basename(b.href)):
                    continue
                bounds.setdefault(i, {"title": None, "signals": ["spine"]})
    else:
        for i, b in enumerate(blocks):
            if i == 0 or blocks[i - 1].doc_index != b.doc_index:
                bounds[i] = {"title": None, "signals": ["spine"]}
        heading_bounds = [i for i, (s, _) in enumerate(scores) if s >= HEADING_THRESHOLD]
        for i in heading_bounds:
            if i not in bounds:
                bounds[i] = {"title": None, "signals": scores[i][1]}
        if len(heading_bounds) >= 3:
            # spine files that start mid-text (e.g. calibre "_split_NNN" files) continue the previous chapter
            for i in list(bounds):
                if i == 0 or bounds[i]["signals"] != ["spine"]:
                    continue
                first = next((x for x in blocks[i:i + 3] if x.text), None)
                di = docinfo.get(blocks[i].doc_index, {})
                if first is not None and not _is_titleish(first) and not FRONT_BACK_HREF.search(
                        posixpath.basename(blocks[i].href)) and di.get("linear", True):
                    del bounds[i]
    bounds.setdefault(0, {"title": None, "signals": ["inizio"]})

    # collapse consecutive heading boundaries (e.g. <h2>Capitolo 3</h2><h3>Il ritorno</h3>)
    keys = sorted(bounds)
    for a, b_ in zip(keys, keys[1:]):
        if a not in bounds:
            continue
        seg = blocks[a:b_]
        first = next((x for x in seg if x.text), None)
        nxt_strong = _chapter_like(blocks[b_].text)[0] >= 2
        first_chap = first is not None and (_chapter_like(first.text)[0] > 0 or RE_NUM_SPACE_TITLE.match(first.text))
        if seg and all(_is_titleish(x) or not x.text for x in seg) and sum(len(x.text) for x in seg) < 150 \
                and "toc" not in bounds[b_]["signals"] and blocks[a].doc_index == blocks[b_].doc_index \
                and (first_chap or not nxt_strong):
            bounds[a]["signals"] = bounds[a]["signals"] + ["unito"]
            del bounds[b_]

    keys = sorted(bounds) + [len(blocks)]
    chapters: list[Chapter] = []
    orphan_imgs: list[dict] = []
    for k in range(len(keys) - 1):
        a, z = keys[k], keys[k + 1]
        seg = [b for b in blocks[a:z] if b.text]
        info = bounds[keys[k]]
        title = info["title"]
        title_from_doc = False
        if not title:
            # heading text, possibly "Capitolo 3" + following short title
            heads = []
            for b in seg[:3]:
                if _is_titleish(b) and len(heads) < 2:
                    heads.append(b.text)
                else:
                    break
            if heads:
                title = " - ".join(heads) if len(heads) == 2 and _chapter_like(heads[0])[0] >= 2 else heads[0]
            else:
                title = docinfo.get(blocks[a].doc_index, {}).get("title") or ""
                title_from_doc = True
        title = _norm(title)[:150] or f"Sezione {len(chapters) + 1}"
        imgs, pi = [], 0
        for b in blocks[a:z]:
            imgs += [{**im, "para": pi} for im in b.images_before]
            pi += 1 if b.text else 0
            imgs += [{**im, "para": pi} for im in b.images_after]
        ch = Chapter(title=title, paragraphs=[b.text for b in seg], source=blocks[a].href,
                     signals=info["signals"], images=imgs)
        ch.title_from_doc = title_from_doc  # type: ignore[attr-defined]
        di = docinfo.get(blocks[a].doc_index, {})
        types = (di.get("types", "") + " " + di.get("guide", "")).split()
        reasons = []
        if FRONT_BACK_TITLE.search(title):
            reasons.append("titolo-non-narrativo")
        if any(t.replace("doc-", "") in FRONT_BACK_EPUBTYPE for t in types) and "bodymatter" not in types:
            reasons.append("epub:type")
        if FRONT_BACK_HREF.search(posixpath.basename(blocks[a].href)) and not RE_CHAPTER_WORD.match(title):
            reasons.append("nome-file")
        if not di.get("linear", True):
            reasons.append("non-lineare")
        if blocks[a].doc_index in toc_docs:
            reasons.append("indice-html")
        if ch.word_count < 40:
            reasons.append("molto-breve")
        if reasons:
            ch.selected = False
            ch.flags = reasons
        if not ch.paragraphs:
            # image-only section (e.g. photo insert): its images go to the end of the previous chapter
            # (or the start of the next one)
            if chapters:
                prev = chapters[-1]
                prev.images += [{**im, "para": len(prev.paragraphs)} for im in ch.images]
            else:
                orphan_imgs += ch.images
            continue
        if orphan_imgs:
            ch.images = [{**im, "para": 0} for im in orphan_imgs] + ch.images
            orphan_imgs = []
        chapters.append(ch)
    return _group_subsections(_merge_part_headers(chapters))


def _toc_bounds(entries: list[dict], blocks: list[Block]) -> tuple[dict[int, str], set]:
    """Map TOC entries to block indices. Entries that point into the same file as their parent entry are
    sub-sections (e.g. Kahneman: chapter file + one anchor per section) and are merged into the parent,
    unless they look like numbered chapters or the merged parent would get too long.
    Returns ({block index: title}, {indices whose sub-sections were merged})."""
    first_in_doc: dict[str, int] = {}
    for i, b in enumerate(blocks):
        first_in_doc.setdefault(b.href, i)
    mapped = []
    parents: dict[int, str] = {}
    for e in entries:
        parents[e["depth"]] = e["title"]
        title = e["title"]
        if _is_bare_number(title) and e["depth"] > 1 and parents.get(e["depth"] - 1):
            title = f'{parents[e["depth"] - 1]} - {title}'
        if e["href"] not in first_in_doc:
            continue
        idx = first_in_doc[e["href"]]
        if e["fragment"]:
            hit = next((i for i in range(idx, len(blocks)) if blocks[i].href == e["href"]
                        and e["fragment"] in blocks[i].ids), None)
            if hit is not None:
                idx = hit
        mapped.append({"idx": idx, "title": title, "raw": e["title"], "depth": e["depth"], "href": e["href"]})

    collapsed: set = set()
    drop: set = set()
    for k, m in enumerate(mapped):
        kids, end = [], len(blocks)
        for j in range(k + 1, len(mapped)):
            if mapped[j]["depth"] <= m["depth"]:
                end = mapped[j]["idx"]
                break
            if mapped[j]["depth"] == m["depth"] + 1:
                kids.append(j)
        same_file = [j for j in kids if mapped[j]["href"] == m["href"] and mapped[j]["idx"] > m["idx"]]
        if not same_file or any(_chapter_like(mapped[j]["raw"])[0] >= 2 for j in same_file):
            continue
        if sum(len(b.text) for b in blocks[m["idx"]:end]) > MAX_COLLAPSED_CHARS:
            continue
        # drop the same-file children and everything nested below them
        for j in same_file:
            drop.add(j)
            for d in range(j + 1, len(mapped)):
                if mapped[d]["depth"] <= mapped[j]["depth"]:
                    break
                drop.add(d)
        collapsed.add(m["idx"])

    out: dict[int, str] = {}
    for k, m in enumerate(mapped):
        if k not in drop and m["idx"] not in out:
            out[m["idx"]] = m["title"]
    return out, collapsed & set(out)


def _covers_book(bounds: dict[int, str], blocks: list[Block], skip_docs: set) -> bool:
    """The boundaries span at least 70 % of the book's text (TOC pages themselves excluded)."""
    if not bounds:
        return False
    total = sum(len(b.text) for b in blocks if b.doc_index not in skip_docs)
    a, z = min(bounds), max(bounds)
    last_doc = blocks[z].doc_index
    while z + 1 < len(blocks) and blocks[z + 1].doc_index == last_doc:
        z += 1
    span = sum(len(b.text) for b in blocks[a:z + 1] if b.doc_index not in skip_docs)
    return total > 0 and span >= 0.7 * total


def _is_bare_number(t: str) -> bool:
    t = t.strip()
    return bool(RE_STANDALONE_NUM.match(t) or RE_STANDALONE_WORDNUM.match(t))


def _num_value(t: str) -> int | None:
    t = t.strip().rstrip(".-–— ").upper()
    if t.isdigit():
        return int(t)
    if re.fullmatch(ROMAN, t):
        vals = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
        total = 0
        for a, b in zip(t, t[1:] + " "):
            v = vals[a]
            total += -v if b != " " and vals.get(b, 0) > v else v
        return total
    words = ["UNO", "DUE", "TRE", "QUATTRO", "CINQUE", "SEI", "SETTE", "OTTO", "NOVE", "DIECI"]
    return words.index(t) + 1 if t in words else (1 if t == "PRIMO" else None)


def _merge_part_headers(chapters: list[Chapter]) -> list[Chapter]:
    """A heading-only section (e.g. 'Parte prima', '1 PROBLEMA') followed by a chapter is merged into it."""
    out: list[Chapter] = []
    i = 0
    while i < len(chapters):
        ch = chapters[i]
        nxt = chapters[i + 1] if i + 1 < len(chapters) else None
        if (nxt is not None and ch.flags == ["molto-breve"] and ch.word_count < 40
                and not getattr(ch, "title_from_doc", False)
                and (_chapter_like(ch.title)[0] > 0 or RE_NUM_SPACE_TITLE.match(ch.title))
                and all(len(p) < 120 for p in ch.paragraphs) and not nxt.flags
                and (_chapter_like(nxt.title)[0] > 0 or nxt.title.startswith(ch.title))):
            title = nxt.title if nxt.title.startswith(ch.title) else f"{ch.title} - {nxt.title}"
            merged = Chapter(title=title, paragraphs=ch.paragraphs + nxt.paragraphs, selected=nxt.selected,
                             flags=[], source=ch.source, signals=nxt.signals + ["unito-parte"],
                             images=ch.images + [{**im, "para": im["para"] + len(ch.paragraphs)}
                                                 for im in nxt.images])
            merged.group = ch.title  # type: ignore[attr-defined]
            out.append(merged)
            i += 2
            continue
        out.append(ch)
        i += 1
    return out


def _group_subsections(chapters: list[Chapter]) -> list[Chapter]:
    """Runs of bare-numbered sections (I, II, III...) that restart under a titled part get the part name
    as prefix, so files read '1 PROBLEMA - II' instead of just 'II'."""
    parent, prev = None, None
    for ch in chapters:
        if not _is_bare_number(ch.title):
            g = getattr(ch, "group", None)
            starts_with_one = any(_is_bare_number(p) and _num_value(p) == 1 for p in ch.paragraphs[:3])
            parent = g or (ch.title if starts_with_one else None)
            prev = 1 if parent else None
            continue
        v = _num_value(ch.title)
        if parent and v is not None and prev is not None and v == prev + 1:
            prev = v
            ch.title = f"{parent} - {ch.title}"
        else:
            parent, prev = None, None
    return chapters


def inspect_epub(path: str | Path, cover_out_dir: str | Path | None = None) -> dict:
    book = EpubBook(path)
    meta = book.metadata(cover_out_dir)
    chapters = detect_chapters(book)
    return {"metadata": meta.to_dict(), "chapters": [c.to_dict(i + 1) for i, c in enumerate(chapters)],
            "toc_entries": len(book.toc()), "spine_items": len(book.spine)}
