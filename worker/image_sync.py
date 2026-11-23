"""Chapter images: export from the EPUB, time-stamp, and store as ID3 SYLT/USLT tags + a JSON sidecar.

Formats written for each chapter that has images (see README, "Images and SYLT"):
  * images/NN-ii.ext        NN = track number, ii = image number within the chapter (01, 02...)
  * SYLT (ID3v2.3, UTF-16, lang ita/eng/epo..., content type 1 = lyrics, timestamp format 2 = milliseconds,
          descriptor "images"): one entry per image, text = "images/NN-ii.ext", time = ms from track start
  * USLT (same lang, descriptor ""): LRC lines "[mm:ss.xx]images/NN-ii.ext", for players that only read
          (synced) lyrics from USLT
  * "NN - Title.json" next to the MP3: {chapter, title, mp3, images: [{file, time_ms, caption, alt, ...}]}
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from audio_encoder import ffmpeg_path

SYLT_DESCRIPTOR = "images"
IMAGES_DIR = "images"
_ISO639_2 = {"it": "ita", "en": "eng", "fr": "fra", "de": "deu", "es": "spa", "pt": "por", "nl": "nld", "eo": "epo"}


def id3_lang(language: str | None) -> str:
    primary = (language or "").strip().lower().replace("_", "-").split("-")[0]
    return _ISO639_2.get(primary, "ita")


def lrc_time(ms: int) -> str:
    """LRC timestamp [mm:ss.xx]; minutes may exceed 59 for long chapters."""
    cs = int(round(ms / 10))
    return f"[{cs // 6000:02d}:{(cs // 100) % 60:02d}.{cs % 100:02d}]"


def _kind(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    head = data[:512].lstrip().lower()
    if head.startswith(b"<?xml") or head.startswith(b"<svg") or b"<svg" in head:
        return "svg"
    return "bin"


def export_image(data: bytes, dest_stem: Path, src_name: str = "") -> tuple[Path, bool]:
    """Write the image as dest_stem.<ext>. JPEG/PNG/GIF are copied byte for byte (original quality);
    WEBP/SVG/other are converted to PNG with ffmpeg (lossless; SVG via ffmpeg's librsvg). If conversion
    fails the original is kept. Returns (path, converted)."""
    kind = _kind(data)
    dest_stem.parent.mkdir(parents=True, exist_ok=True)
    if kind in ("jpg", "png", "gif"):
        out = dest_stem.with_suffix("." + kind)
        _atomic_write(out, data)
        return out, False
    ext = kind if kind != "bin" else (Path(src_name).suffix.lstrip(".").lower() or "bin")
    src = dest_stem.with_name(f".{dest_stem.name}.src.{ext}")
    out = dest_stem.with_suffix(".png")
    tmp = out.with_name(f".{out.name}.part.png")
    src.write_bytes(data)
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        r = subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(src),
                            "-frames:v", "1", str(tmp)], stdin=subprocess.DEVNULL, capture_output=True,
                           creationflags=flags, timeout=60)
        if r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 0:
            os.replace(tmp, out)
            return out, True
    except (OSError, subprocess.SubprocessError):
        pass
    finally:
        src.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)
    out = dest_stem.with_suffix("." + ext)  # conversion not possible: keep the original
    _atomic_write(out, data)
    return out, False


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(f".{path.name}.part")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def write_sync_tags(mp3: Path, entries: list[tuple[str, int]], lang: str) -> None:
    """Add SYLT + USLT frames (ID3v2.3, UTF-16) to an MP3 that already has ID3v2.3 tags."""
    from mutagen.id3 import ID3, SYLT, USLT, Encoding, ID3NoHeaderError

    try:
        tags = ID3(str(mp3))
    except ID3NoHeaderError:
        tags = ID3()
    tags.delall("SYLT")
    tags.delall("USLT")
    tags.add(SYLT(encoding=Encoding.UTF16, lang=lang, format=2, type=1, desc=SYLT_DESCRIPTOR,
                  text=[(text, int(ms)) for text, ms in entries]))
    tags.add(USLT(encoding=Encoding.UTF16, lang=lang, desc="",
                  text="\n".join(f"{lrc_time(ms)}{text}" for text, ms in entries)))
    tags.save(str(mp3), v2_version=3, v1=1)


def write_sidecar(path: Path, doc: dict) -> None:
    _atomic_write(path, (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def read_sync_tags(mp3: Path) -> dict:
    """For tests/diagnostics: {"sylt": [(text, ms)], "uslt": str, "lang": str, "version": (2, 3, 0)}."""
    from mutagen.id3 import ID3

    tags = ID3(str(mp3))
    sylt = tags.getall("SYLT")
    uslt = tags.getall("USLT")
    return {"sylt": list(sylt[0].text) if sylt else [], "sylt_desc": sylt[0].desc if sylt else None,
            "lang": sylt[0].lang if sylt else None, "format": sylt[0].format if sylt else None,
            "type": sylt[0].type if sylt else None, "encoding": int(sylt[0].encoding) if sylt else None,
            "uslt": uslt[0].text if uslt else "", "version": tags.version}
