"""TTS engine abstraction layer.

Every engine implements TtsEngineProvider. The rest of the pipeline (EPUB
extraction, chunking, encoding, tagging, UI) only talks to this interface, so
switching Kokoro <-> Piper is a matter of changing engine_id/voice_id.
"""
from __future__ import annotations

import abc
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import soundfile as sf


from errors import SetupError as TtsSetupError  # noqa: E402,F401  (re-export, kept for compatibility)


@dataclass
class VoiceInfo:
    id: str
    name: str
    language: str
    gender: str = ""
    quality: str = ""
    engine: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class TtsEngineProvider(abc.ABC):
    engine_id: str = ""

    @abc.abstractmethod
    def list_voices(self, language: str = "it") -> list[VoiceInfo]:
        ...

    @abc.abstractmethod
    def synthesize(self, text: str, voice_id: str, speed: float) -> tuple[np.ndarray, int]:
        """Return (mono float32 samples, sample_rate)."""

    def synthesize_to_wav(self, text: str, voice_id: str, speed: float, out_wav_path: Path) -> None:
        audio, sr = self.synthesize(text, voice_id, speed)
        sf.write(str(out_wav_path), audio, sr, subtype="PCM_16")

    def warm_up(self, voice_id: str) -> None:  # optional
        pass
