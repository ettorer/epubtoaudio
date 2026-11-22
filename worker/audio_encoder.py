"""WAV -> MP3 encoding with ffmpeg, ID3v2.3 tags and embedded cover."""
from __future__ import annotations

import os
import sys
import re
import shutil
import subprocess
import threading
from pathlib import Path

from errors import SetupError, WorkerError

OUTPUT_SAMPLE_RATE = 24000
ALLOWED_BITRATES = ("64k", "96k", "128k")
_INVALID = re.compile(r'[/\\:*?"<>|\x00-\x1f]')


class EncodeCancelled(Exception):
    pass


_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.I)


def sanitize_filename(title: str, max_len: int = 120) -> str:
    """Valid on Linux, macOS and Windows; keeps accented letters."""
    s = _INVALID.sub(" ", title)
    s = re.sub(r"\s+", " ", s).strip().lstrip(".").rstrip(". ")
    s = s[:max_len].rstrip(". ")
    if not s:
        return "Capitolo"
    return f"_{s}" if _RESERVED.match(s) else s


def chapter_filename(index: int, title: str) -> str:
    return f"{index:02d} - {sanitize_filename(title)}.mp3"


def _extra_tool_dirs() -> list[str]:
    if sys.platform == "darwin":
        return ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"]
    if os.name == "nt":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        local = os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
        return [str(Path(pf) / "ffmpeg" / "bin"), r"C:\ffmpeg\bin", str(Path(local) / "Microsoft" / "WinGet" / "Links")]
    return ["/usr/local/bin", "/usr/bin"]


def ffmpeg_path() -> str:
    """$EPUB_TO_AUDIO_FFMPEG, then PATH, then the usual install folders of each OS."""
    env = os.environ.get("EPUB_TO_AUDIO_FFMPEG")
    p = env if env and Path(env).is_file() else shutil.which("ffmpeg")
    if not p:
        p = shutil.which("ffmpeg", path=os.pathsep.join(_extra_tool_dirs()))
    if not p:
        raise SetupError("ffmpeg_missing", "ffmpeg not found. Install it with: sudo apt install ffmpeg")
    return p


def build_ffmpeg_cmd(wav: Path, out_tmp: Path, *, title: str, artist: str, album: str, track: int, total: int,
                     year: str = "", genre: str = "Audiobook", cover: Path | None = None,
                     bitrate: str = "64k") -> list[str]:
    if bitrate not in ALLOWED_BITRATES:
        bitrate = "64k"
    cmd = [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(wav)]
    if cover:
        cmd += ["-i", str(cover), "-map", "0:a", "-map", "1:v"]
        # ID3 readers only reliably support JPEG/PNG: copy JPEG, re-encode anything else to JPEG
        if cover.suffix.lower() in (".jpg", ".jpeg"):
            cmd += ["-c:v", "copy"]
        else:
            cmd += ["-c:v", "mjpeg", "-q:v", "2", "-pix_fmt", "yuvj420p"]
        cmd += ["-disposition:v", "attached_pic",
                "-metadata:s:v", "title=Cover", "-metadata:s:v", "comment=Cover (front)"]
    else:
        cmd += ["-map", "0:a"]
    cmd += ["-ac", "1", "-ar", str(OUTPUT_SAMPLE_RATE), "-c:a", "libmp3lame", "-b:a", bitrate,
            "-id3v2_version", "3", "-write_id3v1", "1",
            "-metadata", f"title={title}", "-metadata", f"artist={artist}", "-metadata", f"album_artist={artist}",
            "-metadata", f"album={album}", "-metadata", f"track={track}/{total}", "-metadata", f"genre={genre}"]
    if year:
        cmd += ["-metadata", f"date={year}"]
    cmd += ["-f", "mp3", str(out_tmp)]
    return cmd


def encode_chapter(wav: Path, final_mp3: Path, cancel: threading.Event | None = None, post_process=None,
                   **tags) -> None:
    """Encode to a temp file next to the target, then atomically rename.
    A final .mp3 therefore exists only if it is complete. [post_process] (e.g. writing SYLT tags) runs on
    the temp file before the rename."""
    final_mp3 = Path(final_mp3)
    tmp = final_mp3.with_name(f".{final_mp3.name}.part")
    cmd = build_ffmpeg_cmd(Path(wav), tmp, **tags)
    # no console window flashing on Windows
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            creationflags=flags)
    try:
        while True:
            try:
                _, err = proc.communicate(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                if cancel is not None and cancel.is_set():
                    proc.kill()
                    proc.wait()
                    raise EncodeCancelled()
        if proc.returncode != 0:
            details = err.decode(errors="replace")[-800:]
            raise WorkerError("ffmpeg_failed", f"ffmpeg failed ({proc.returncode}): {details}",
                              code=proc.returncode, details=details)
        if post_process is not None:
            post_process(tmp)
        os.replace(tmp, final_mp3)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
