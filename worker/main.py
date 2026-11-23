#!/usr/bin/env python3
"""epub-to-audio worker: JSON-lines protocol over stdin/stdout.

Requests (one JSON object per line):
  {"id": "1", "cmd": "ping"}
  {"id": "2", "cmd": "list_voices", "engine": "kokoro"|"piper", "language": "it", "piper_models_dir": "..."}
  {"id": "3", "cmd": "inspect", "epub": "/path/book.epub"}
  {"id": "4", "cmd": "sample", "engine": "...", "voice": "...", "speed": 1.0, "text": "...",
          "reading_language": "it"|"eo"}
  {"id": "5", "cmd": "convert", "engine": "...", "voice": "...", "speed": 1.0, "output_dir": "...",
          "reading_language": "it"|"eo",
          "bitrate": "64k", "overwrite": false, "cover": "/path/cover.jpg"|null,
          "metadata": {"title","author","year","genre"},
          "chapters": [{"index": 1, "title": "...", "paragraphs": ["..."]}, ...]}
  {"id": "6", "cmd": "cancel", "target": "5"}
  {"id": "7", "cmd": "shutdown"}

"reading_language" (optional, default "it") = pronunciation rules applied to the text. Voices are always
Italian; "eo" (Esperanto) is Piper-only: an Italian Piper voice reads with espeak-ng's Esperanto rules
(error code "reading_language_unsupported" with Kokoro). With "eo" the default sample text is Esperanto
and the SYLT/USLT language is "epo".

Every response/event carries the request id:
  {"id": "...", "event": "result", "data": {...}}
  {"id": "...", "event": "error", "message": "...", "kind": "setup"|"error"}
  {"id": "...", "event": "progress", ...}   (convert only)
  {"id": "...", "event": "cancelled"}
One-shot CLI mode for scripting/tests:  main.py inspect book.epub  |  main.py run requests.jsonl
"""
from __future__ import annotations

import json
import os
import queue
import re
import shutil
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

_out = sys.stdout


def protect_stdout() -> None:
    """Everything libraries print goes to stderr; only emit() writes JSON to the real stdout."""
    global _out
    # UTF-8 + "\n" on every OS (Windows would default to the ANSI code page and "\r\n")
    _out = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8", newline="\n")
    os.dup2(2, 1)
    for stream in (sys.stdin, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.stdout = sys.stderr


os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

from audio_encoder import EncodeCancelled, chapter_filename, encode_chapter  # noqa: E402
from epub_parser import EpubBook, inspect_epub  # noqa: E402
import image_sync  # noqa: E402
from errors import WorkerError  # noqa: E402
from tts.registry import EngineRegistry  # noqa: E402

_write_lock = threading.Lock()
TMP_ROOT = Path(tempfile.gettempdir()) / "epub-to-audio"
MAX_CHUNK = 400
PARAGRAPH_PAUSE = 0.45
TITLE_PAUSE = 0.9


class Cancelled(Exception):
    pass


READING_LANGUAGES = ("it", "eo")
DEFAULT_SAMPLE_TEXT = {
    "it": "Questo è un campione della voce selezionata.",
    "eo": "Saluton! Ĉi tio estas specimeno de la elektita voĉo, kiu legas en Esperanto.",
}


def reading_language(req: dict) -> str:
    """Reading language of a sample/convert request: "it" (default) or "eo"; "eo-XX"/"EO" are accepted."""
    raw = str(req.get("reading_language") or "it").strip().lower().replace("_", "-").split("-")[0] or "it"
    if raw not in READING_LANGUAGES:
        raise WorkerError("reading_language_unsupported", f"Unsupported reading language '{raw}'",
                          engine=req.get("engine", ""), language=raw)
    return raw


def synthesize(eng, text: str, voice: str, speed: float, language: str):
    """Italian keeps the original 3-argument call, so any engine implementing the old interface still works."""
    if language == "it":
        return eng.synthesize(text, voice, speed)
    return eng.synthesize(text, voice, speed, language=language)


def check_language(eng, language: str) -> None:
    if language not in getattr(eng, "reading_languages", ("it",)):
        raise WorkerError("reading_language_unsupported",
                          f"Engine '{eng.engine_id}' cannot read language '{language}'"
                          + (" (Esperanto needs the Piper engine)" if language == "eo" else ""),
                          engine=eng.engine_id, language=language)


def emit(obj: dict) -> None:
    line = json.dumps(obj, ensure_ascii=False)
    with _write_lock:
        _out.write(line + "\n")
        _out.flush()


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


# ------------------------------------------------------------------ chunking
_SENT = re.compile(r"(?<=[\.\!\?…;:»”\"])\s+(?=[\"«“A-ZÀ-ÖØ-Ý0-9—–-])")


def split_text(paragraph: str, max_len: int = MAX_CHUNK) -> list[str]:
    paragraph = paragraph.strip()
    if len(paragraph) <= max_len:
        return [paragraph] if paragraph else []
    sentences = _SENT.split(paragraph)
    chunks, cur = [], ""
    for s in sentences:
        while len(s) > max_len:  # very long sentence: cut at comma / space
            cut = max(s.rfind(", ", 0, max_len), s.rfind(" ", 0, max_len))
            cut = cut if cut > max_len // 3 else max_len
            head, s = s[:cut + 1].strip(), s[cut + 1:].strip()
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(head)
        if cur and len(cur) + 1 + len(s) > max_len:
            chunks.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def plan_chunks(title: str, paragraphs: list[str]) -> list[tuple[str, float]]:
    """List of (text, pause_after_seconds). Title is spoken first unless the text already starts with it."""
    return [(t, pause) for t, pause, _ in plan_chunks_indexed(title, paragraphs)]


def plan_chunks_indexed(title: str, paragraphs: list[str]) -> list[tuple[str, float, int]]:
    """Like plan_chunks, plus the index of the source paragraph of each chunk (-1 = spoken title).
    A chunk never spans two paragraphs, so paragraph starts are exact chunk boundaries."""
    out: list[tuple[str, float, int]] = []
    paras = [(i, p) for i, p in enumerate(paragraphs) if p and p.strip()]
    def norm(x: str) -> str:
        return re.sub(r"\W+", "", x.lower())

    tn, fn = norm(title or ""), norm(paras[0][1]) if paras else ""
    already_spoken = bool(tn and fn and (tn.startswith(fn) or fn.startswith(tn)))
    if tn and not already_spoken:
        out.append((title.rstrip(".") + ".", TITLE_PAUSE, -1))
    for i, p in paras:
        parts = split_text(p)
        for j, c in enumerate(parts):
            out.append((c, PARAGRAPH_PAUSE if j == len(parts) - 1 else 0.12, i))
    return out


def image_times_ms(plan: list[tuple[str, float, int]], chunk_samples: list[int], sr: int,
                   paras: list[int]) -> list[int]:
    """Exact start time (ms) of each paragraph index in [paras] = samples written before its first chunk
    (speech + pauses). [chunk_samples][k] = samples of chunk k including its pause. An index past the
    last chunk maps to the end of the audio."""
    starts: list[tuple[int, int]] = []  # (paragraph index, samples before chunk)
    acc = 0
    for (_, _, pi), n in zip(plan, chunk_samples):
        starts.append((pi, acc))
        acc += n
    out = []
    for p in paras:
        out.append(round(next((s for pi, s in starts if pi >= p), acc) * 1000 / sr))
    return out


# ------------------------------------------------------------------ worker
class Worker:
    def __init__(self) -> None:
        self.engines = EngineRegistry()
        self.jobs: "queue.Queue[dict]" = queue.Queue()
        self.cancel_events: dict[str, threading.Event] = {}
        self.running = True
        TMP_ROOT.mkdir(parents=True, exist_ok=True)

    def engine(self, req: dict):
        return self.engines.get(req.get("engine", "kokoro"), req.get("piper_models_dir"))

    # --- commands
    def cmd_ping(self, req):
        return {"pong": True, "pid": os.getpid(), "python": sys.version.split()[0]}

    def cmd_list_voices(self, req):
        eng = self.engine(req)
        return {"engine": eng.engine_id, "voices": [v.to_dict() for v in eng.list_voices(req.get("language", "it"))]}

    def cmd_inspect(self, req):
        cover_dir = Path(tempfile.mkdtemp(prefix="cover_", dir=TMP_ROOT))
        return inspect_epub(req["epub"], cover_dir)

    def cmd_sample(self, req):
        eng = self.engine(req)
        lang = reading_language(req)
        check_language(eng, lang)
        text = (req.get("text") or "").strip() or DEFAULT_SAMPLE_TEXT[lang]
        text = text[:600]
        t0 = time.time()
        audio, sr = synthesize(eng, text, req["voice"], float(req.get("speed", 1.0)), lang)
        out = Path(req.get("out") or (TMP_ROOT / f"sample_{eng.engine_id}_{req['voice']}_{int(time.time()*1000)}.wav"))
        sf.write(str(out), audio, sr, subtype="PCM_16")
        return {"path": str(out), "seconds": round(len(audio) / sr, 2), "elapsed": round(time.time() - t0, 2)}

    def cmd_convert(self, req, cancel: threading.Event):
        rid = req["id"]
        eng = self.engine(req)
        voice, speed = req["voice"], float(req.get("speed", 1.0))
        reading = reading_language(req)
        check_language(eng, reading)  # before creating anything
        out_dir = Path(req["output_dir"]).expanduser()
        out_dir.mkdir(parents=True, exist_ok=True)
        md = req.get("metadata") or {}
        cover = req.get("cover")
        cover = Path(cover) if cover and Path(cover).exists() else None
        chapters = req["chapters"]
        total = len(chapters)
        bitrate = req.get("bitrate", "64k")
        overwrite = bool(req.get("overwrite", False))
        eng.warm_up(voice)
        plans = [plan_chunks_indexed(c["title"], c.get("paragraphs") or [c.get("text", "")]) for c in chapters]
        export_images = bool(req.get("export_images", True))
        book = None
        if export_images and req.get("epub") and any(c.get("images") for c in chapters):
            book = EpubBook(req["epub"])
        # lyrics language: what is actually spoken (Esperanto reading -> "epo"), else the book's dc:language
        lang = image_sync.id3_lang("eo" if reading == "eo" else md.get("language"))
        total_chunks = sum(len(p) for p in plans) or 1
        t_start = time.time()
        done_chunks = 0
        produced, skipped = [], []
        tmpdir = Path(tempfile.mkdtemp(prefix="conv_", dir=TMP_ROOT))

        def progress(**kw):
            emit({"id": rid, "event": "progress", "elapsed": round(time.time() - t_start, 1),
                  "overall": round(done_chunks / total_chunks, 4), "total_chapters": total, **kw})

        try:
            for n, (ch, plan) in enumerate(zip(chapters, plans), start=1):
                track = int(ch.get("index", n))
                final = out_dir / chapter_filename(track, ch["title"])
                images = (ch.get("images") or []) if book is not None else []
                sidecar = final.with_suffix(".json")
                # resume: a finished MP3 is skipped only if its image sidecar exists too (timestamps
                # come from the synthesis, so a missing sidecar means the chapter must be redone)
                if final.exists() and final.stat().st_size > 0 and not overwrite and \
                        (not images or sidecar.exists()):
                    done_chunks += len(plan)
                    skipped.append(str(final))
                    progress(stage="skipped", chapter=n, chapter_title=ch["title"], chunk=len(plan),
                             chunks=len(plan), file=str(final))
                    continue
                wav = tmpdir / f"ch{n:03d}.wav"
                sr_ref = None
                writer = None
                chunk_samples: list[int] = []
                try:
                    for k, (text, pause, _pi) in enumerate(plan, start=1):
                        if cancel.is_set():
                            raise Cancelled()
                        progress(stage="synth", chapter=n, chapter_title=ch["title"], chunk=k, chunks=len(plan))
                        audio, sr = synthesize(eng, text, voice, speed, reading)
                        if writer is None:
                            sr_ref = sr
                            writer = sf.SoundFile(str(wav), "w", samplerate=sr, channels=1, subtype="PCM_16")
                        if sr != sr_ref:
                            raise WorkerError("sample_rate_mismatch", "Inconsistent sample rate between chunks")
                        writer.write(audio)
                        writer.write(np.zeros(int(sr * pause), dtype=np.float32))
                        chunk_samples.append(len(audio) + int(sr * pause))
                        done_chunks += 1
                finally:
                    if writer is not None:
                        writer.close()
                if cancel.is_set():
                    raise Cancelled()
                progress(stage="encode", chapter=n, chapter_title=ch["title"], chunk=len(plan), chunks=len(plan))
                post, sidecar_doc = None, None
                if images and sr_ref:
                    sidecar_doc, entries = self._export_images(book, images, plan, chunk_samples, sr_ref,
                                                               out_dir, track, ch["title"], final.name)
                    post = lambda tmp, e=entries: image_sync.write_sync_tags(tmp, e, lang)  # noqa: E731
                encode_chapter(wav, final, cancel, post_process=post, title=ch["title"], artist=md.get("author", ""),
                               album=md.get("title", ""), track=track, total=int(req.get("track_total", total)),
                               year=str(md.get("year", "") or ""), genre=md.get("genre") or "Audiobook",
                               cover=cover, bitrate=bitrate)
                wav.unlink(missing_ok=True)
                if sidecar_doc is not None:
                    image_sync.write_sidecar(sidecar, sidecar_doc)  # after the MP3: resume marker
                produced.append(str(final))
                progress(stage="chapter_done", chapter=n, chapter_title=ch["title"], chunk=len(plan),
                         chunks=len(plan), file=str(final))
        except (Cancelled, EncodeCancelled):
            raise Cancelled()
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
            for part in out_dir.glob(".*.mp3.part"):
                part.unlink(missing_ok=True)
        return {"produced": produced, "skipped": skipped, "elapsed": round(time.time() - t_start, 1),
                "output_dir": str(out_dir)}

    @staticmethod
    def _export_images(book, images, plan, chunk_samples, sr, out_dir, track, title, mp3_name):
        """Export the chapter's images to images/NN-ii.ext and compute their timestamps.
        Returns (sidecar document, [(relative file, ms)])."""
        times = image_times_ms(plan, chunk_samples, sr, [int(im.get("para", 0)) for im in images])
        entries, items = [], []
        for i, (im, ms) in enumerate(zip(images, times), start=1):
            stem = out_dir / image_sync.IMAGES_DIR / f"{track:02d}-{i:02d}"
            path, converted = image_sync.export_image(book.read(im["href"]), stem, im["href"])
            rel = f"{image_sync.IMAGES_DIR}/{path.name}"
            entries.append((rel, ms))
            items.append({"file": rel, "time_ms": ms, "time": image_sync.lrc_time(ms).strip("[]"),
                          "paragraph": int(im.get("para", 0)), "caption": im.get("caption", ""),
                          "alt": im.get("alt", ""), "decorative": bool(im.get("decorative")),
                          "width": im.get("width") or None, "height": im.get("height") or None,
                          "source": im["href"], "converted": converted})
        doc = {"chapter": track, "title": title, "mp3": mp3_name,
               "duration_ms": round(sum(chunk_samples) * 1000 / sr), "images": items}
        return doc, entries

    # --- plumbing
    def run_job(self, req: dict) -> None:
        rid = req.get("id")
        cmd = req.get("cmd")
        cancel = self.cancel_events.setdefault(str(rid), threading.Event())
        try:
            if cancel.is_set():
                raise Cancelled()
            fn = getattr(self, f"cmd_{cmd}", None)
            if fn is None:
                raise WorkerError("internal", f"Unknown command: {cmd}", details=f"unknown command {cmd}")
            data = fn(req, cancel) if cmd == "convert" else fn(req)
            emit({"id": rid, "event": "result", "data": data})
        except Cancelled:
            emit({"id": rid, "event": "cancelled"})
        except WorkerError as e:
            emit({"id": rid, "event": "error", "kind": e.kind, "code": e.code, "params": e.params, "message": str(e)})
        except FileNotFoundError as e:
            emit({"id": rid, "event": "error", "kind": "error", "code": "file_not_found",
                  "params": {"path": str(e.filename or "")}, "message": str(e)})
        except Exception as e:  # noqa: BLE001
            log(traceback.format_exc())
            emit({"id": rid, "event": "error", "kind": "error", "code": "internal",
                  "params": {"details": f"{type(e).__name__}: {e}"}, "message": f"{type(e).__name__}: {e}"})
        finally:
            self.cancel_events.pop(str(rid), None)

    def job_loop(self) -> None:
        while True:
            req = self.jobs.get()
            if req is None:
                return
            self.run_job(req)

    def serve(self, stream, wait: bool = False) -> None:
        t = threading.Thread(target=self.job_loop, daemon=True)
        t.start()
        emit({"id": None, "event": "ready", "pid": os.getpid()})
        for line in stream:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError as e:
                emit({"id": None, "event": "error", "kind": "error", "code": "internal",
                      "params": {"details": f"invalid JSON: {e}"}, "message": f"Invalid JSON: {e}"})
                continue
            cmd = req.get("cmd")
            if cmd == "cancel":
                ev = self.cancel_events.setdefault(str(req.get("target")), threading.Event())
                ev.set()
                emit({"id": req.get("id"), "event": "result", "data": {"cancelling": req.get("target")}})
            elif cmd in ("ping", "list_voices"):
                threading.Thread(target=self.run_job, args=(req,), daemon=True).start()
            elif cmd == "shutdown":
                for ev in self.cancel_events.values():
                    ev.set()
                break
            else:
                self.jobs.put(req)
        if not wait:
            # stdin closed or shutdown: the app is gone, so stop any running job (cleans temp files)
            for ev in list(self.cancel_events.values()):
                ev.set()
            while not self.jobs.empty():
                try:
                    self.jobs.get_nowait()
                except queue.Empty:
                    break
        self.jobs.put(None)
        t.join(None if wait else 30)


def main(argv: list[str]) -> int:
    protect_stdout()
    w = Worker()
    if len(argv) >= 3 and argv[1] == "inspect":
        emit(w.cmd_inspect({"epub": argv[2]}))
        return 0
    if len(argv) >= 3 and argv[1] == "run":
        with open(argv[2], encoding="utf-8") as f:
            w.serve(f, wait=True)
        return 0
    w.serve(sys.stdin)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
