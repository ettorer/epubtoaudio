from __future__ import annotations

from errors import WorkerError

from .base import TtsEngineProvider
from .kokoro_tts import KokoroEngine
from .piper_tts import PiperEngine


class EngineRegistry:
    """Keeps one instance per engine so loaded models stay cached."""

    def __init__(self) -> None:
        self._engines: dict[str, TtsEngineProvider] = {}

    def get(self, engine_id: str, piper_models_dir: str | None = None) -> TtsEngineProvider:
        if engine_id not in ("kokoro", "piper"):
            raise WorkerError("unknown_engine", f"Unknown engine: {engine_id}", engine=engine_id)
        eng = self._engines.get(engine_id)
        if eng is None:
            eng = KokoroEngine() if engine_id == "kokoro" else PiperEngine(piper_models_dir)
            self._engines[engine_id] = eng
        if isinstance(eng, PiperEngine):
            eng.set_models_dir(piper_models_dir)
        return eng
