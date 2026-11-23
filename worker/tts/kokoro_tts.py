"""Kokoro-82M engine (primary). Runs fully offline from the HF cache."""
from __future__ import annotations

import os
import threading

import numpy as np

from errors import SetupError

from .base import TtsEngineProvider, VoiceInfo

REPO_ID = "hexgrad/Kokoro-82M"
SAMPLE_RATE = 24000

_VOICES = {
    "it": [
        VoiceInfo("if_sara", "Sara", "it", "F", "", "kokoro"),
        VoiceInfo("im_nicola", "Nicola", "it", "M", "", "kokoro"),
    ]
}

SETUP_HELP = (
    "Kokoro is not available. Check that the venv contains 'kokoro' and that the "
    "hexgrad/Kokoro-82M weights (kokoro-v1_0.pth, config.json, voices/if_sara.pt, voices/im_nicola.pt) "
    "are in ~/.cache/huggingface/hub. To download them (once, online): "
    "HF_HUB_OFFLINE=0 python -c \"from kokoro import KPipeline; p=KPipeline(lang_code='i', repo_id='hexgrad/Kokoro-82M'); "
    "list(p('ciao', voice='if_sara'))\""
)


class KokoroEngine(TtsEngineProvider):
    engine_id = "kokoro"

    def __init__(self) -> None:
        self._pipeline = None
        self._lock = threading.Lock()

    def list_voices(self, language: str = "it") -> list[VoiceInfo]:
        return list(_VOICES.get(language[:2], []))

    def _get_pipeline(self):
        if self._pipeline is None:
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            try:
                from kokoro import KPipeline  # heavy import, lazy
                self._pipeline = KPipeline(lang_code="i", repo_id=REPO_ID)
            except Exception as e:  # noqa: BLE001
                raise SetupError("kokoro_setup", f"{SETUP_HELP}\nDetails: {e}", details=e) from e
        return self._pipeline

    def warm_up(self, voice_id: str) -> None:
        pipe = self._get_pipeline()
        try:
            pipe.load_voice(voice_id)
        except Exception as e:  # noqa: BLE001
            raise SetupError("kokoro_voice_missing", f"Kokoro voice '{voice_id}' not in cache. {SETUP_HELP}\nDetails: {e}",
                             voice=voice_id, details=e) from e

    def synthesize(self, text: str, voice_id: str, speed: float, language: str = "it") -> tuple[np.ndarray, int]:
        self.check_reading_language(language)  # Italian only (Esperanto is Piper-only)
        with self._lock:
            self.warm_up(voice_id)
            pipe = self._get_pipeline()
            parts = []
            for result in pipe(text, voice=voice_id, speed=float(speed)):
                audio = result.audio
                if audio is None:
                    continue
                if hasattr(audio, "detach"):
                    audio = audio.detach().cpu().numpy()
                parts.append(np.asarray(audio, dtype=np.float32).reshape(-1))
        if not parts:
            return np.zeros(0, dtype=np.float32), SAMPLE_RATE
        return np.concatenate(parts), SAMPLE_RATE
