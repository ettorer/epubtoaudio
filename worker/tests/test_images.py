"""Chapter images: detection positions, export, SYLT/USLT tags, JSON sidecar, timestamps and resume."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import image_sync  # noqa: E402
import main  # noqa: E402
from epub_parser import image_size, inspect_epub  # noqa: E402
from tests import make_epub  # noqa: E402

SR = 22050


class FakeEngine:
    """Deterministic 'speech': 90 samples per character, so every chunk duration is known exactly."""
    engine_id = "fake"

    def warm_up(self, voice):
        pass

    def synthesize(self, text, voice, speed):
        return np.full(len(text) * 90, 0.01, dtype=np.float32), SR


def test_image_positions_in_inspect(tmp_path):
    res = inspect_epub(make_epub.epub_with_images(tmp_path / "img.epub"), tmp_path)
    chs = {c["title"]: c for c in res["chapters"]}
    c1, c2, c3 = chs["Capitolo 1"], chs["Capitolo 2"], chs["Capitolo 3"]
    assert [(i["href"].split("/")[-1], i["para"]) for i in c1["images"]] == [
        ("fig1.jpg", 3), ("schema.svg", len(c1["paragraphs"]))]
    assert c1["paragraphs"][3] == "Figura 1.1. Un grafico."  # caption stays in the spoken text
    assert c1["images"][0]["caption"] == "Figura 1.1. Un grafico." and c1["images"][0]["alt"] == "Grafico"
    assert c1["images"][0]["width"] == 64 and not c1["images"][0]["decorative"]
    assert [(i["href"].split("/")[-1], i["para"], i["caption"]) for i in c2["images"]] == [
        ("fig2.png", 1, "Figura 2.1.")]
    assert c3["images"] == []
    logo = chs["Colophon"]["images"][0]
    assert logo["decorative"] and not chs["Colophon"]["selected"]
    assert all("cover" not in i["href"] for c in res["chapters"] for i in c["images"])
    assert image_size(make_epub.tiny_png(200, 120)) == (200, 120)


def test_image_times_are_exact_chunk_boundaries():
    plan = main.plan_chunks_indexed("Titolo", ["Uno.", "", "Tre tre.", "Quattro."])
    samples = [100, 200, 300, 400]  # title, p0, p2, p3
    assert [pi for _, _, pi in plan] == [-1, 0, 2, 3]
    ms = main.image_times_ms(plan, samples, 1000, [0, 1, 2, 3, 4])
    assert ms == [100, 300, 300, 600, 1000]  # empty paragraph 1 -> start of next one; past the end -> end


def _convert(worker, epub, chapters, out_dir, **kw):
    req = {"id": "t", "engine": "fake", "voice": "v", "speed": 1.0, "output_dir": str(out_dir), "bitrate": "64k",
           "epub": str(epub), "metadata": {"title": "Libro", "author": "A", "language": "it-IT"},
           "chapters": chapters, **kw}
    import threading
    return worker.cmd_convert(req, threading.Event())


@pytest.fixture()
def converted(tmp_path, monkeypatch):
    epub = make_epub.epub_with_images(tmp_path / "img.epub")
    res = inspect_epub(epub, tmp_path)
    sel = [c for c in res["chapters"] if c["title"].startswith("Capitolo")]
    chapters = [{"index": i, "title": c["title"], "paragraphs": c["paragraphs"], "images": c["images"]}
                for i, c in enumerate(sel, start=1)]
    worker = main.Worker()
    monkeypatch.setattr(worker, "engine", lambda req: FakeEngine())
    out = tmp_path / "out"
    r = _convert(worker, epub, chapters, out, cover=res["metadata"]["cover_path"])
    return worker, epub, chapters, out, r


def test_convert_writes_images_sylt_uslt_and_json(converted):
    from mutagen.mp3 import MP3

    worker, epub, chapters, out, r = converted
    assert len(r["produced"]) == 3
    # chapter 1: expected times computed independently from the chunk plan and the fake durations
    plan = main.plan_chunks_indexed(chapters[0]["title"], chapters[0]["paragraphs"])
    durs = [len(t) * 90 + int(SR * pause) for t, pause, _ in plan]
    def start_of(p):
        return round(sum(d for (_, _, pi), d in zip(plan, durs) if pi < p) * 1000 / SR)
    exp = [start_of(3), round(sum(durs) * 1000 / SR)]

    mp3 = out / "01 - Capitolo 1.mp3"
    tags = image_sync.read_sync_tags(mp3)
    assert tags["version"][:2] == (2, 3)
    assert tags["sylt"] == [("images/01-01.jpg", exp[0]), ("images/01-02.png", exp[1])]
    assert tags["sylt_desc"] == "images" and tags["lang"] == "ita" and tags["format"] == 2 and tags["type"] == 1
    assert tags["encoding"] == 1  # UTF-16 (valid in ID3v2.3)
    assert tags["uslt"].splitlines() == [f"{image_sync.lrc_time(exp[0])}images/01-01.jpg",
                                         f"{image_sync.lrc_time(exp[1])}images/01-02.png"]
    times = [t for _, t in tags["sylt"]]
    assert times == sorted(times) and times[0] > 0
    # the MP3 is as long as the synthesized audio, so the last image sits at the end
    assert abs(MP3(str(mp3)).info.length * 1000 - exp[1]) < 150

    doc = json.loads((out / "01 - Capitolo 1.json").read_text(encoding="utf-8"))
    assert doc["chapter"] == 1 and doc["mp3"] == "01 - Capitolo 1.mp3"
    assert [(i["file"], i["time_ms"], i["caption"]) for i in doc["images"]] == [
        ("images/01-01.jpg", exp[0], "Figura 1.1. Un grafico."), ("images/01-02.png", exp[1], "")]
    assert doc["images"][1]["converted"] is True  # SVG rasterized to PNG
    assert (out / "images/01-01.jpg").read_bytes() == make_epub.TINY_JPEG  # copied byte for byte
    assert (out / "images/01-02.png").read_bytes()[:4] == b"\x89PNG"
    # cover still embedded next to SYLT/USLT
    from mutagen.id3 import ID3
    assert ID3(str(mp3)).getall("APIC")
    # chapter 2: image right after the heading; chapter 3: no image -> no JSON, no sync tags
    t2 = image_sync.read_sync_tags(out / "02 - Capitolo 2.mp3")["sylt"]
    assert t2[0][0] == "images/02-01.png" and t2[0][1] > 0
    assert not (out / "03 - Capitolo 3.json").exists()
    assert image_sync.read_sync_tags(out / "03 - Capitolo 3.mp3")["sylt"] == []


def test_resume_skips_consistently_and_redoes_missing_sidecar(converted):
    worker, epub, chapters, out, _ = converted
    r = _convert(worker, epub, chapters, out)
    assert r["produced"] == [] and len(r["skipped"]) == 3
    (out / "02 - Capitolo 2.json").unlink()
    r = _convert(worker, epub, chapters, out)
    assert [Path(p).name for p in r["produced"]] == ["02 - Capitolo 2.mp3"]
    assert (out / "02 - Capitolo 2.json").exists()
    # export disabled: nothing image-related is needed, the MP3s are just skipped
    r = _convert(worker, epub, chapters, out, export_images=False)
    assert len(r["skipped"]) == 3


def test_lrc_time_and_lang():
    assert image_sync.lrc_time(0) == "[00:00.00]"
    assert image_sync.lrc_time(61234) == "[01:01.23]"
    assert image_sync.lrc_time(75 * 60000 + 5000) == "[75:05.00]"
    assert image_sync.id3_lang("en-US") == "eng" and image_sync.id3_lang("UND") == "ita"
