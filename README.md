# epub_to_audio: EPUB → audiolibro MP3 (offline, italiano)

Desktop app (Flutter: Linux, Windows, macOS) that converts an EPUB into **one MP3 per chapter**, fully offline, with
**Kokoro-82M** (voices `if_sara`, `im_nicola`) or **Piper** (all `it_IT-*` voices). UI in Italian (default) or English.

## Architecture

```
lib/                      Flutter UI (Dart)
  models/                 BookMetadata, ChapterItem, TtsEngineConfig/VoiceInfo, ConversionProgress
  services/               WorkerProcessClient (JSON-lines), AudioSamplePlayer, SettingsStore, AppState
  screens/                HomeScreen, ChapterReviewScreen, ConversionProgressScreen, settings dialog
worker/                   Python worker (bundled as Flutter assets)
  main.py                 persistent JSON-lines server: ping, list_voices, inspect, sample, convert, cancel, shutdown
  epub_parser.py          OPF/spine/nav/ncx parsing, cleaning, multi-signal chapter detection
  audio_encoder.py        ffmpeg WAV→MP3 (mono, 24 kHz), ID3v2.3 tags, cover, atomic rename
  tts/base.py             TtsEngineProvider abstraction (list_voices, synthesize_to_wav)
  tts/kokoro_tts.py       Kokoro engine (HF cache, offline)
  tts/piper_tts.py        Piper engine (local .onnx models)
  tests/                  pytest suite, test-EPUB builder, end-to-end worker test
```

The UI starts the worker **once** with `Process.start` and keeps it running, so TTS models stay loaded
(the first Kokoro sample takes about 10 s, later ones about 2 s). All inference and encoding run in the worker, never in the UI isolate.

## Installation (Linux / Windows / macOS)

The app has three parts. You install them once, while you are online:

1. a **Python venv** with Kokoro and Piper;
2. the **system tools** ffmpeg and (optionally) espeak-ng;
3. the **voice models**: Kokoro weights in the Hugging Face cache and Piper `.onnx` files in the app's models folder.

After that, everything runs offline.

| | Linux | Windows | macOS |
|---|---|---|---|
| Default Python (changeable in ⚙) | `~/kokoro-worker/.venv/bin/python` | `%USERPROFILE%\kokoro-worker\.venv\Scripts\python.exe` | `~/kokoro-worker/.venv/bin/python` |
| Piper models folder | `~/.local/share/epub-to-audio/piper-voices` (or `$XDG_DATA_HOME/...`) | `%APPDATA%\epub-to-audio\piper-voices` | `~/Library/Application Support/epub-to-audio/piper-voices` |
| Bundled worker | `bundle/data/flutter_assets/worker/main.py` | `Release\data\flutter_assets\worker\main.py` | `epub_to_audio.app/Contents/Frameworks/App.framework/Resources/flutter_assets/worker/main.py` |
| Kokoro weights (HF cache) | `~/.cache/huggingface/hub` | `%USERPROFILE%\.cache\huggingface\hub` | `~/.cache/huggingface/hub` |

### 1. Python (3.11 or 3.12)

Supported Python versions (checked on PyPI, Nov 2026):

* `kokoro` 0.9.4 requires Python **≥3.10 and <3.13**.
* The current `torch` and `onnxruntime` (the Piper runtime) require **≥3.11**.
* `piper-tts` 1.8 needs ≥3.9 and ships wheels for Linux x86_64/aarch64, Windows x64 and macOS (Intel and Apple Silicon).

Use **Python 3.11 or 3.12**. Python 3.13 or newer will not work with kokoro.

> **Intel Macs:** current torch and onnxruntime publish macOS wheels for **Apple Silicon (arm64) only**, so on an Intel Mac pip falls back to old versions or fails. Apple Silicon is strongly recommended.

**Linux (Ubuntu/Debian)**
```bash
sudo apt install python3.12 python3.12-venv
python3.12 -m venv ~/kokoro-worker/.venv
~/kokoro-worker/.venv/bin/pip install --upgrade pip
# optional but recommended: CPU-only torch (avoids ~2 GB of CUDA libraries)
~/kokoro-worker/.venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
~/kokoro-worker/.venv/bin/pip install kokoro soundfile piper-tts beautifulsoup4 lxml
```

**Windows (PowerShell)**: install Python 3.12 x64 from python.org (or `winget install Python.Python.3.12`), then:
```powershell
py -3.12 -m venv $env:USERPROFILE\kokoro-worker\.venv
& $env:USERPROFILE\kokoro-worker\.venv\Scripts\python.exe -m pip install --upgrade pip
& $env:USERPROFILE\kokoro-worker\.venv\Scripts\python.exe -m pip install kokoro soundfile piper-tts beautifulsoup4 lxml
```
(The torch wheel on PyPI for Windows is already CPU-only, so the extra index isn't needed.)

**macOS**
```bash
brew install python@3.12
python3.12 -m venv ~/kokoro-worker/.venv
~/kokoro-worker/.venv/bin/pip install --upgrade pip
~/kokoro-worker/.venv/bin/pip install kokoro soundfile piper-tts beautifulsoup4 lxml
```

### 2. espeak-ng (optional) and ffmpeg (required)

**espeak-ng** is used for phonemization. Both `piper-tts` (its own espeak-ng data) and Kokoro's `misaki` (through `espeakng-loader`) already **bundle** it inside the venv, so a system install is optional. It's a fallback if a bundled copy fails to load.

* Linux: `sudo apt install espeak-ng`
* macOS: `brew install espeak-ng`
* Windows: download `espeak-ng.msi` (1.52.0) from https://github.com/espeak-ng/espeak-ng/releases and install it. It installs to `C:\Program Files\eSpeak NG\`. The app automatically sets `PHONEMIZER_ESPEAK_LIBRARY=C:\Program Files\eSpeak NG\libespeak-ng.dll` for the worker if that file exists and the variable is not already set. You can also set it yourself in *System → Environment variables*.

**ffmpeg** encodes the MP3s.

* Linux: `sudo apt install ffmpeg`
* macOS: `brew install ffmpeg`
* Windows: `winget install Gyan.FFmpeg`, or unzip a "release essentials" build from https://www.gyan.dev/ffmpeg/builds/ and add its `bin` folder to `PATH`.

How the tools are found:

* The app extends the worker's `PATH`:
  * macOS: `/opt/homebrew/bin`, `/usr/local/bin` and `/opt/local/bin`. This matters because apps started from Finder do not get the shell `PATH`.
  * Windows: `C:\Program Files\eSpeak NG`, `C:\Program Files\ffmpeg\bin`, `C:\ffmpeg\bin` and `%LOCALAPPDATA%\Microsoft\WinGet\Links`.
* Setting `EPUB_TO_AUDIO_FFMPEG=/full/path/to/ffmpeg` overrides everything.

### 3. Voice models (once, online)

**Kokoro**: download the weights and the two Italian voices into the Hugging Face cache. The app runs the worker with `HF_HUB_OFFLINE=1`, so this has to happen beforehand:
```bash
# Linux / macOS
HF_HUB_OFFLINE=0 ~/kokoro-worker/.venv/bin/python -c "from kokoro import KPipeline; p=KPipeline(lang_code='i', repo_id='hexgrad/Kokoro-82M'); [list(p('ciao', voice=v)) for v in ('if_sara','im_nicola')]"
```
```powershell
# Windows
$env:HF_HUB_OFFLINE="0"; & $env:USERPROFILE\kokoro-worker\.venv\Scripts\python.exe -c "from kokoro import KPipeline; p=KPipeline(lang_code='i', repo_id='hexgrad/Kokoro-82M'); [list(p('ciao', voice=v)) for v in ('if_sara','im_nicola')]"
```

**Piper**: the Italian voices are `it_IT-paola-medium`, `it_IT-riccardo-x_low`, `it_IT-serena-medium` and `it_IT-serena-high`, from https://huggingface.co/rhasspy/piper-voices/tree/main/it/it_IT. Each voice needs both its `.onnx` file and its `.onnx.json` file.
```bash
# Linux (macOS: D="$HOME/Library/Application Support/epub-to-audio/piper-voices")
D="$HOME/.local/share/epub-to-audio/piper-voices"; mkdir -p "$D"
for v in paola/medium riccardo/x_low serena/medium serena/high; do
  n="it_IT-${v%/*}-${v#*/}"
  for ext in onnx onnx.json; do
    curl -L -o "$D/$n.$ext" "https://huggingface.co/rhasspy/piper-voices/resolve/main/it/it_IT/$v/$n.$ext"
  done
done
```
```powershell
# Windows
$D = "$env:APPDATA\epub-to-audio\piper-voices"; New-Item -ItemType Directory -Force $D | Out-Null
foreach ($v in "paola/medium","riccardo/x_low","serena/medium","serena/high") {
  $s, $q = $v.Split("/"); $n = "it_IT-$s-$q"
  foreach ($ext in "onnx","onnx.json") {
    Invoke-WebRequest "https://huggingface.co/rhasspy/piper-voices/resolve/main/it/it_IT/$v/$n.$ext" -OutFile "$D\$n.$ext"
  }
}
```

### 4. Build and run

Install the Flutter SDK, then check the setup with `flutter doctor`.

**Linux**
```bash
sudo apt install clang cmake ninja-build pkg-config libgtk-3-dev liblzma-dev libstdc++-12-dev \
     libgstreamer1.0-dev libgstreamer-plugins-base1.0-dev gstreamer1.0-plugins-good zenity
flutter pub get
flutter build linux --release
./build/linux/x64/release/bundle/epub_to_audio
```
`zenity` provides the file dialogs and GStreamer handles sample playback.

**Windows**: needs Visual Studio 2022 (not VS Code) with the **"Desktop development with C++"** workload.
```powershell
flutter pub get
flutter build windows --release
.\build\windows\x64\runner\Release\epub_to_audio.exe
```
Distribute the whole `Release` folder, which contains the `data\` folder with the worker.

**macOS**: needs Xcode, plus CocoaPods if `flutter doctor` asks for it.
```bash
flutter pub get
flutter build macos --release
open build/macos/Build/Products/Release/epub_to_audio.app
```
* The App Sandbox is **disabled** in `macos/Runner/*.entitlements`. A sandboxed app cannot start the external venv Python or write to arbitrary folders.
* The build is unsigned, so on first launch you must right-click → *Open*, or allow it in *System Settings → Privacy & Security*.

During development, `flutter run -d linux|windows|macos` uses `worker/main.py` from the source tree. The Python path, the worker script and the Piper models folder can all be changed in **Impostazioni** (⚙).

### Offline use

Once steps 1–3 are done, no network is needed:

* the worker runs with `HF_HUB_OFFLINE=1`;
* Piper reads its local `.onnx` files;
* ffmpeg and espeak-ng are local.

Temporary WAV files go to the OS temp folder (`tempfile.gettempdir()/epub-to-audio`) and are removed after each chapter or on cancel.

### This PC (Linux)

Everything above is already installed here:

* venv `~/kokoro-worker/.venv` (Python 3.12);
* Kokoro weights in `~/.cache/huggingface/hub/models--hexgrad--Kokoro-82M`;
* all four Italian Piper voices in `~/.local/share/epub-to-audio/piper-voices`.

The Windows and macOS builds have **not** been built or tested yet. They were prepared from Linux only.

## Usage

1. **Apri EPUB…**: metadata (title, author, year), cover and detected chapters are shown; tags are editable.
2. **Rivedi capitoli**: rename, check/uncheck, drag to reorder, **Dividi** (pick the paragraph that starts the new chapter),
   **Unisci con il successivo**, text preview. Front/back matter (Copertina, Indice, Copyright, Ringraziamenti…) is
   detected and unchecked by default.
3. **Voce**: choose the engine (Kokoro / Piper), then a voice of that engine, then the speed. **Genera campione** synthesizes
   the start of the first selected chapter (or custom text) and plays it in the app.
4. **Scegli copertina** (png/jpg/jpeg/webp) to override the EPUB cover; **Scegli cartella** for the output (remembered).
   Optional subfolder per book, MP3 quality 64k (default) / 96k / 128k mono.
5. **Avvia conversione**: shows Capitolo X di N, block progress, overall %, elapsed time and estimated remaining time; **Annulla** stops cleanly.

Output: `NN - Titolo capitolo.mp3`, mono 24 kHz, ID3v2.3: title, artist (+album artist), album, track `n/N`,
genre `Audiobook`, year, front cover (non-JPEG covers are converted to JPEG).

**Resume:** every MP3 is written to a hidden `.NAME.mp3.part` and atomically renamed when complete. Re-running the
conversion skips chapters whose MP3 already exists (unless *Rigenera i capitoli già presenti* is checked). Cancelling
removes temporary WAV/part files.

## Localization (UI language)

* Standard Flutter `gen-l10n` (`flutter_localizations` + `intl`), configured in `l10n.yaml`, with `generate: true` in pubspec.
* Strings live in `lib/l10n/app_it.arb` (template, default) and `lib/l10n/app_en.arb`. Generated
  `lib/l10n/app_localizations*.dart` files are committed. Run `flutter gen-l10n` after editing ARB files.
  `tool/gen_arb.py` holds both languages side by side and regenerates the two ARB files (`python3 tool/gen_arb.py`).
* The **language dropdown (🌐 Italiano / English) is in the app bar** of the main screen. The choice is saved
  (`ui_language` in shared_preferences) and applied immediately, without restarting.
* Worker errors carry a stable `code` + `params` (see `worker/errors.py`) and are translated in the UI by
  `lib/services/ui_text.dart`. The worker's `message` is an English fallback for the log. Chapter flags are codes too.
* The metadata panel shows the EPUB's `dc:language` as declared in the OPF (display only).
* Adding a language: add `lib/l10n/app_xx.arb`, run `flutter gen-l10n`, add `xx` to `AppState.supportedUiLanguages`
  and to `UiLanguageDropdown.names`.

## Chapter detection (worker/epub_parser.py)

Weighted signals:
* nav.xhtml / toc.ncx entries mapped onto spine items and `#anchors`. Very coarse TOC entries (>15k chars containing
  ≥2 strong headings) are split further. Bare numbered sub-sections (I, II, …) get their part name as a prefix.
* Without a usable TOC: spine file starts, plus headings (the top heading level used in the book weighs most) and Italian
  patterns at block start (`Capitolo N|primo|XII`, `Cap. N`, `Parte N`, standalone `1`/`II`/`UNO`, `3. Titolo`, Prologo/Epilogo…).
* Formatting: chapter-like CSS classes, rare paragraph classes, bold, ALL CAPS styled titles (typical of Word/calibre exports).
* "Short previous page" heuristic: with `epub:type="pagebreak"` markers, a chapter-like block after a page much shorter than the
  median scores higher. Otherwise a short previous block (not a list or quote) gives a small bonus.
* Penalties: numbers inside lists or quotes, numbers not followed by real text, TOC lines (`Capitolo 1 ..... 5`).
* Calibre `_split_NNN` files that start mid-chapter are merged back. Heading-only "Parte" pages are merged into the next chapter.
* Front/back matter is flagged via title, file name, `epub:type`/guide, `linear="no"` or very short length (selected=false).

## Tests

```bash
cd worker
~/kokoro-worker/.venv/bin/python -m pytest -q            # parser + chunking unit tests (synthetic EPUBs)
~/kokoro-worker/.venv/bin/python tests/e2e_worker.py /tmp/e2a-e2e   # real Kokoro+Piper synthesis, resume, cancel
cd .. && flutter analyze && flutter test
```

## Worker protocol (JSON lines)

Request: `{"id": "7", "cmd": "convert", "engine": "kokoro", "voice": "if_sara", "speed": 1.0, "output_dir": "...",
"bitrate": "64k", "overwrite": false, "cover": "/path.jpg", "metadata": {...}, "chapters": [{"index": 1, "title": "...", "paragraphs": [...]}]}`
Events: `{"id": "7", "event": "progress", "stage": "synth|encode|chapter_done|skipped", "chapter": 3, "total_chapters": 14,
"chunk": 12, "chunks": 45, "overall": 0.21, "elapsed": 812.3}`, then `result` | `error` (`kind: setup|error`, `code`, `params`, `message`) | `cancelled`.
Cancel: `{"id": "8", "cmd": "cancel", "target": "7"}`. Library output is redirected to stderr, so stdout carries only protocol lines.
