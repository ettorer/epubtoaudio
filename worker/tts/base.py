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
from errors import WorkerError  # noqa: E402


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
    #: Reading languages (pronunciation rules) the engine can apply to the text, ISO 639-1. Voices are
    #: Italian; Piper can also read Esperanto with an Italian voice (espeak-ng "eo" phonemization).
    reading_languages: tuple[str, ...] = ("it",)

    @abc.abstractmethod
    def list_voices(self, language: str = "it") -> list[VoiceInfo]:
        ...

    @abc.abstractmethod
    def synthesize(self, text: str, voice_id: str, speed: float, language: str = "it") -> tuple[np.ndarray, int]:
        """Return (mono float32 samples, sample_rate). [language] = reading language (see reading_languages);
        the default "it" keeps the voice's own pronunciation."""

    def synthesize_to_wav(self, text: str, voice_id: str, speed: float, out_wav_path: Path,
                          language: str = "it") -> None:
        audio, sr = self.synthesize(text, voice_id, speed, language=language)
        sf.write(str(out_wav_path), audio, sr, subtype="PCM_16")

    def check_reading_language(self, language: str) -> None:
        if language not in self.reading_languages:
            raise WorkerError("reading_language_unsupported",
                              f"Engine '{self.engine_id}' cannot read language '{language}'"
                              + (" (Esperanto needs the Piper engine)" if language == "eo" else ""),
                              engine=self.engine_id, language=language)

    def warm_up(self, voice_id: str) -> None:  # optional
        pass
