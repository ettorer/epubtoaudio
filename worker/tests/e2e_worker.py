"""End-to-end smoke test of the persistent worker (real TTS + ffmpeg).

Usage: python tests/e2e_worker.py OUT_DIR
Produces 2 Kokoro chapter MP3s (EPUB cover) and 1 Piper chapter MP3 (PNG cover override),
checks resume (skip) and cancellation (no partial files left).
"""
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from tests import make_epub  # noqa: E402


class Client:
    def __init__(self):
        self.p = subprocess.Popen([sys.executable, str(HERE.parent / "main.py")], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
        assert json.loads(self.p.stdout.readline())["event"] == "ready"
        self.n = 0

    def send(self, **req):
        self.n += 1
        req["id"] = str(self.n)
        self.p.stdin.write(json.dumps(req) + "\n")
        self.p.stdin.flush()
        return req["id"]

    def wait(self, rid, on_progress=None):
        for line in self.p.stdout:
            ev = json.loads(line)
            if ev.get("id") != rid:
                continue
            if ev["event"] == "progress":
                if on_progress:
                    on_progress(ev)
                continue
            return ev
        raise RuntimeError("worker exited")

    def call(self, **req):
        return self.wait(self.send(**req))


def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    epub = make_epub.epub3_separate_files(out / "test.epub")
    png = out / "cover.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x336699:s=600x600",
                    "-frames:v", "1", str(png)], check=True)
    c = Client()
    print("ping", c.call(cmd="ping")["data"])
    print("kokoro voices", [v["id"] for v in c.call(cmd="list_voices", engine="kokoro")["data"]["voices"]])
    print("piper voices", [v["id"] for v in c.call(cmd="list_voices", engine="piper")["data"]["voices"]])
    insp = c.call(cmd="inspect", epub=str(epub))["data"]
    md = insp["metadata"]
    story = [ch for ch in insp["chapters"] if ch["selected"]]
    chapters = [{"index": i + 1, "title": ch["title"], "paragraphs": ch["paragraphs"]} for i, ch in enumerate(story)]

    for eng, voice in (("kokoro", "if_sara"), ("kokoro", "im_nicola"), ("piper", "it_IT-paola-medium")):
        t = time.time()
        r = c.call(cmd="sample", engine=eng, voice=voice, speed=1.0, text="Buongiorno, questo è un campione.")
        print(f"sample {eng}/{voice}: {r['data']['seconds']}s audio in {time.time()-t:.1f}s wall")
    t = time.time()
    c.call(cmd="sample", engine="kokoro", voice="if_sara", speed=1.0, text="Seconda prova, modello già caricato.")
    print(f"sample kokoro (cached model) {time.time()-t:.1f}s wall")

    meta = {"title": md["title"], "author": md["author"], "year": md["year"], "genre": "Audiobook"}
    last = {}

    def prog(ev):
        key = (ev["chapter"], ev["stage"])
        if key != last.get("k"):
            print(f"  Capitolo {ev['chapter']} di {ev['total_chapters']} [{ev['stage']}] "
                  f"blocco {ev['chunk']}/{ev['chunks']} tot {ev['overall']*100:.0f}% t={ev['elapsed']}s")
            last["k"] = key

    kdir = out / "kokoro"
    rid = c.send(cmd="convert", engine="kokoro", voice="if_sara", speed=1.0, output_dir=str(kdir), bitrate="64k",
                 cover=md["cover_path"], metadata=meta, chapters=chapters)
    r = c.wait(rid, prog)
    print("kokoro convert:", r["event"], r.get("data") or r.get("message"))
    assert r["event"] == "result" and len(r["data"]["produced"]) == 2

    r = c.call(cmd="convert", engine="kokoro", voice="if_sara", speed=1.0, output_dir=str(kdir), bitrate="64k",
               cover=md["cover_path"], metadata=meta, chapters=chapters)
    print("resume run:", r["data"]["produced"], "skipped", len(r["data"]["skipped"]))
    assert not r["data"]["produced"] and len(r["data"]["skipped"]) == 2

    pdir = out / "piper"
    rid = c.send(cmd="convert", engine="piper", voice="it_IT-paola-medium", speed=1.1, output_dir=str(pdir),
                 bitrate="96k", cover=str(png), metadata=meta, chapters=chapters[:1])
    r = c.wait(rid, prog)
    print("piper convert:", r["event"], r.get("data") or r.get("message"))
    assert r["event"] == "result" and len(r["data"]["produced"]) == 1

    # cancellation: start, cancel after first progress event
    cdir = out / "cancel"
    rid = c.send(cmd="convert", engine="kokoro", voice="im_nicola", speed=1.0, output_dir=str(cdir),
                 metadata=meta, chapters=chapters)
    seen = []

    def cancel_on_first(ev):
        if not seen:
            seen.append(ev)
            c.send(cmd="cancel", target=rid)
    r = c.wait(rid, cancel_on_first)
    left = list(cdir.iterdir()) if cdir.exists() else []
    print("cancel:", r["event"], "files left:", left)
    assert r["event"] == "cancelled" and not left
    c.send(cmd="shutdown")
    c.p.wait(timeout=30)
    print("E2E OK")


if __name__ == "__main__":
    import tempfile
    main(Path(sys.argv[1] if len(sys.argv) > 1 else Path(tempfile.gettempdir()) / "e2a-e2e"))
