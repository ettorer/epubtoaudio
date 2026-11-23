"""Reading language (Esperanto with an Italian Piper voice): request parsing, engine override/restore, ID3 lang."""
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import image_sync  # noqa: E402
import main  # noqa: E402
from errors import WorkerError  # noqa: E402
from tts.kokoro_tts import KokoroEngine  # noqa: E402
from tts.piper_tts import DEFAULT_MODELS_DIR, PiperEngine  # noqa: E402

SAMPLE = ("La ĉevalo kuras rapide tra la herbejo. Ĝis revido, mia kara amiko! Ĉu vi ŝatas legi la ĵurnalon "
          "matene? La ĥoro kantis bele, kaj ni aŭdis ĝin de malproksime.")


class FakePiperVoice:
    """Records which espeak voice is active when synthesize() runs."""

    def __init__(self):
        self.config = SimpleNamespace(espeak_voice="it", sample_rate=22050)
        self.seen = []

    def synthesize(self, text, syn_config=None):
        self.seen.append(self.config.espeak_voice)
        yield SimpleNamespace(audio_float_array=np.zeros(10, dtype=np.float32), sample_rate=22050)


class BoomVoice(FakePiperVoice):
    def synthesize(self, text, syn_config=None):
        self.seen.append(self.config.espeak_voice)
        raise RuntimeError("boom")
        yield  # pragma: no cover


def _piper_with(voice):
    eng = PiperEngine("/nonexistent")
    eng._load = lambda voice_id: voice
    return eng


def test_request_reading_language_default_and_normalization():
    assert main.reading_language({}) == "it"
    assert main.reading_language({"reading_language": None}) == "it"
    assert main.reading_language({"reading_language": ""}) == "it"
    assert main.reading_language({"reading_language": "EO"}) == "eo"
    assert main.reading_language({"reading_language": "eo_XX"}) == "eo"
    with pytest.raises(WorkerError) as e:
        main.reading_language({"reading_language": "fr"})
    assert e.value.code == "reading_language_unsupported"


def test_piper_uses_eo_phonemizer_and_restores_original():
    voice = FakePiperVoice()
    eng = _piper_with(voice)
    eng.synthesize("Saluton", "it_IT-paola-medium", 1.0, language="eo")
    eng.synthesize("Ciao", "it_IT-paola-medium", 1.0)
    eng.synthesize("Ciao", "it_IT-paola-medium", 1.0, language="it")
    assert voice.seen == ["eo", "it", "it"]
    assert voice.config.espeak_voice == "it"


def test_piper_restores_original_after_error():
    voice = BoomVoice()
    eng = _piper_with(voice)
    with pytest.raises(RuntimeError):
        eng.synthesize("Saluton", "v", 1.0, language="eo")
    assert voice.seen == ["eo"] and voice.config.espeak_voice == "it"


def test_engines_reading_languages():
    assert PiperEngine.reading_languages == ("it", "eo")
    assert KokoroEngine.reading_languages == ("it",)
    with pytest.raises(WorkerError) as e:
        KokoroEngine().synthesize("Saluton", "if_sara", 1.0, language="eo")  # fails before loading Kokoro
    assert e.value.code == "reading_language_unsupported" and e.value.params == {"engine": "kokoro", "language": "eo"}


def test_id3_lang_esperanto():
    assert image_sync.id3_lang("eo") == "epo"
    assert image_sync.id3_lang("eo-XX") == "epo"
    assert image_sync.id3_lang("it-IT") == "ita"


class FakeEngine:
    def __init__(self, engine_id="fake", langs=("it",)):
        self.engine_id, self.reading_languages, self.calls = engine_id, langs, []

    def warm_up(self, voice):
        pass

    def synthesize(self, text, voice, speed, language="it"):
        self.calls.append((text, language))
        return np.full(100, 0.01, dtype=np.float32), 22050


class OldEngine:
    """Implements the old 3-argument interface only."""
    engine_id = "old"

    def synthesize(self, text, voice, speed):
        return np.zeros(22050, dtype=np.float32), 22050


def test_sample_default_text_and_language(tmp_path, monkeypatch):
    w = main.Worker()
    eng = FakeEngine("piper", ("it", "eo"))
    monkeypatch.setattr(w, "engine", lambda req: eng)
    w.cmd_sample({"engine": "piper", "voice": "v", "reading_language": "eo", "out": str(tmp_path / "eo.wav")})
    w.cmd_sample({"engine": "piper", "voice": "v", "out": str(tmp_path / "it.wav")})
    assert eng.calls[0] == (main.DEFAULT_SAMPLE_TEXT["eo"], "eo")
    assert eng.calls[1] == (main.DEFAULT_SAMPLE_TEXT["it"], "it")
    assert main.DEFAULT_SAMPLE_TEXT["eo"].startswith("Saluton! Ĉi tio")
    # an engine with the old interface still works for Italian
    monkeypatch.setattr(w, "engine", lambda req: OldEngine())
    assert w.cmd_sample({"engine": "old", "voice": "v", "out": str(tmp_path / "old.wav")})["seconds"] > 0


def test_esperanto_refused_by_italian_only_engine_before_any_output(tmp_path, monkeypatch):
    w = main.Worker()
    monkeypatch.setattr(w, "engine", lambda req: FakeEngine("kokoro"))
    with pytest.raises(WorkerError) as e:
        w.cmd_sample({"engine": "kokoro", "voice": "if_sara", "reading_language": "eo"})
    assert e.value.code == "reading_language_unsupported"
    out = tmp_path / "out"
    with pytest.raises(WorkerError):
        w.cmd_convert({"id": "c", "engine": "kokoro", "voice": "if_sara", "reading_language": "eo",
                       "output_dir": str(out), "chapters": [{"index": 1, "title": "T", "paragraphs": ["Saluton."]}]},
                      threading.Event())
    assert not out.exists()


def test_convert_passes_reading_language(tmp_path, monkeypatch):
    w = main.Worker()
    eng = FakeEngine("piper", ("it", "eo"))
    monkeypatch.setattr(w, "engine", lambda req: eng)
    r = w.cmd_convert({"id": "c", "engine": "piper", "voice": "v", "reading_language": "eo", "output_dir": str(tmp_path),
                       "metadata": {"title": "Libro", "language": "eo"},
                       "chapters": [{"index": 1, "title": "Ĉapitro unu", "paragraphs": ["Saluton, amiko."]}]},
                      threading.Event())
    assert len(r["produced"]) == 1
    assert eng.calls and all(lang == "eo" for _, lang in eng.calls)


VOICE = DEFAULT_MODELS_DIR / "it_IT-paola-medium.onnx"


@pytest.mark.skipif(not VOICE.exists(), reason="it_IT-paola-medium not installed")
def test_real_italian_voice_has_every_esperanto_phoneme():
    pytest.importorskip("piper")
    eng = PiperEngine()
    voice = eng._load("it_IT-paola-medium")
    original = voice.config.espeak_voice
    voice.config.espeak_voice = "eo"
    try:
        phonemes = [p for sent in voice.phonemize(SAMPLE) for p in sent]
    finally:
        voice.config.espeak_voice = original
    assert "tʃ" in "".join(phonemes)  # ĉ
    missing = {p for p in phonemes if p not in voice.config.phoneme_id_map}
    assert not missing
    audio, sr = eng.synthesize("Saluton, amiko.", "it_IT-paola-medium", 1.0, language="eo")
    assert len(audio) > sr // 4 and voice.config.espeak_voice == original
