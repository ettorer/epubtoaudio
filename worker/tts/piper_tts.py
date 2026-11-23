"""Piper engine (secondary). Voices are local *.onnx + *.onnx.json files."""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

import numpy as np

from errors import SetupError

from .base import TtsEngineProvider, VoiceInfo

def _default_models_dir() -> Path:
    """Same per-OS default as the app (lib/services/platform_paths.dart)."""
    home = Path.home()
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = home / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")
    return base / "epub-to-audio" / "piper-voices"


DEFAULT_MODELS_DIR = _default_models_dir()


#: Reading language -> espeak-ng voice used for phonemization. None = the voice's own (from its .onnx.json).
#: Esperanto is read by an Italian voice: espeak-ng's "eo" rules (bundled in piper-tts) produce IPA whose
#: phonemes all exist in the Italian voices' phoneme_id_map.
ESPEAK_VOICES: dict[str, str | None] = {"it": None, "eo": "eo"}


class PiperEngine(TtsEngineProvider):
    engine_id = "piper"
    reading_languages = tuple(ESPEAK_VOICES)

    def __init__(self, models_dir: str | Path | None = None) -> None:
        self.models_dir = Path(models_dir) if models_dir else DEFAULT_MODELS_DIR
        self._voices: dict[str, object] = {}
        self._lock = threading.Lock()

    def set_models_dir(self, models_dir: str | Path | None) -> None:
        new = Path(models_dir) if models_dir else DEFAULT_MODELS_DIR
        if new != self.models_dir:
            self.models_dir = new
            self._voices.clear()

    def list_voices(self, language: str = "it") -> list[VoiceInfo]:
        out: list[VoiceInfo] = []
        if not self.models_dir.is_dir():
            return out
        for onnx in sorted(self.models_dir.glob("*.onnx")):
            cfg_path = onnx.with_suffix(".onnx.json")
            if not cfg_path.exists():
                continue
            vid = onnx.stem  # e.g. it_IT-paola-medium
            lang = vid.split("-")[0]
            if language and not lang.lower().startswith(language[:2].lower()):
                continue
            parts = vid.split("-")
            speaker = parts[1] if len(parts) > 1 else vid
            quality = parts[2] if len(parts) > 2 else ""
            try:
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
                quality = cfg.get("audio", {}).get("quality", quality) or quality
            except Exception:  # noqa: BLE001
                pass
            out.append(VoiceInfo(vid, f"{speaker.capitalize()} ({quality})", lang, "", quality, "piper"))
        return out

    def _load(self, voice_id: str):
        v = self._voices.get(voice_id)
        if v is None:
            model = self.models_dir / f"{voice_id}.onnx"
            if not model.exists() or not model.with_suffix(".onnx.json").exists():
                raise SetupError(
                    "piper_model_missing",
                    f"Piper model '{voice_id}' not found in {self.models_dir}. Download {voice_id}.onnx and "
                    f"{voice_id}.onnx.json from https://huggingface.co/rhasspy/piper-voices",
                    voice=voice_id, dir=self.models_dir)
            try:
                from piper import PiperVoice
            except Exception as e:  # noqa: BLE001
                raise SetupError("piper_not_installed", f"piper-tts is not installed in the venv: pip install piper-tts ({e})",
                                 details=e) from e
            v = PiperVoice.load(str(model))
            self._voices[voice_id] = v
        return v

    def warm_up(self, voice_id: str) -> None:
        self._load(voice_id)

    def synthesize(self, text: str, voice_id: str, speed: float, language: str = "it") -> tuple[np.ndarray, int]:
        from piper import SynthesisConfig
        self.check_reading_language(language)
        with self._lock:
            voice = self._load(voice_id)
            cfg = SynthesisConfig(length_scale=1.0 / max(0.25, float(speed)))
            parts, sr = [], voice.config.sample_rate
            # Voices are cached and shared: the espeak voice is overridden only for this call (under the
            # lock, so no other synthesis sees it) and always restored.
            original = voice.config.espeak_voice
            override = ESPEAK_VOICES.get(language)
            try:
                if override:
                    voice.config.espeak_voice = override
                for chunk in voice.synthesize(text, syn_config=cfg):
                    parts.append(np.asarray(chunk.audio_float_array, dtype=np.float32).reshape(-1))
                    sr = chunk.sample_rate
            finally:
                voice.config.espeak_voice = original
        if not parts:
            return np.zeros(0, dtype=np.float32), sr
        return np.concatenate(parts), sr
