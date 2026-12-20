"""--whisper-backend auto (audit F-04): faster-whisper on an NVIDIA GPU when it is installed,
else openai-whisper; what the console passes; and openai-whisper when faster-whisper fails."""
import asyncio
import logging
from types import SimpleNamespace

import pytest

import voxa


@pytest.mark.parametrize("cuda, installed, offline, cached, backend", [
    (True, True, False, False, "faster"),
    (True, False, False, False, "openai"),      # not installed
    (False, True, False, False, "openai"),      # no NVIDIA GPU
    (True, True, True, True, "faster"),         # offline, and the model is on disk
    (True, True, True, False, "openai"),        # offline, and it would have to download it
])
def test_auto_picks_faster_whisper_only_on_a_gpu_it_can_use(cuda, installed, offline, cached,
                                                           backend):
    assert voxa.pick_whisper_backend(cuda, installed, offline, cached) == backend


def test_faster_whisper_calls_turbo_large_v3_turbo():
    assert voxa._faster_model_name("turbo") == "large-v3-turbo"
    assert voxa._faster_model_name("base") == "base"


class _Torch:
    def __init__(self, cuda):
        self.cuda = SimpleNamespace(is_available=lambda: cuda)


def _args(backend, device="auto", offline=False):
    return SimpleNamespace(whisper_backend=backend, whisper_model="turbo", device=device,
                           offline=offline, subtitles=None)


@pytest.fixture
def gpu(monkeypatch):
    """A CUDA GPU and faster-whisper, with nothing on disk."""
    monkeypatch.setattr(voxa, "torch", _Torch(True))
    monkeypatch.setattr(voxa, "_has_module", lambda name: name == "faster_whisper")
    monkeypatch.setattr(voxa, "_faster_whisper_on_disk", lambda name: False)


def test_auto_becomes_the_backend_it_picks(gpu, monkeypatch):
    args = _args("auto")
    voxa.resolve_whisper_backend(args)
    assert (args.whisper_backend, args.whisper_backend_auto) == ("faster", True)
    # its stage signature is that of the backend asked for by name, so a run resumes
    assert (voxa.stage_signature("transcription", args)
            == voxa.stage_signature("transcription", _args("faster")))
    # the CPU, asked for, keeps openai-whisper
    cpu = _args("auto", device="cpu")
    voxa.resolve_whisper_backend(cpu)
    assert cpu.whisper_backend == "openai"
    # offline without the model on disk: openai-whisper, not a download
    offline = _args("auto", offline=True)
    voxa.resolve_whisper_backend(offline)
    assert offline.whisper_backend == "openai"
    # no GPU at all
    monkeypatch.setattr(voxa, "torch", _Torch(False))
    none = _args("auto")
    voxa.resolve_whisper_backend(none)
    assert none.whisper_backend == "openai"


@pytest.mark.parametrize("backend", ["openai", "faster", "gigaam"])
def test_a_backend_asked_for_by_name_stays(gpu, backend):
    args = _args(backend, device="cpu")
    voxa.resolve_whisper_backend(args)
    assert (args.whisper_backend, args.whisper_backend_auto) == (backend, False)


def _transcribing(monkeypatch, fails):
    ran = []

    def transcribe_audio(path, model, backend, device, language=None):
        ran.append(backend)
        if backend in fails:
            raise RuntimeError("Library libcudnn_ops.so.9 is not found")
        return [{"start": 0.0, "end": 1.0, "text": "hi"}], "en"
    monkeypatch.setattr(voxa, "transcribe_audio", transcribe_audio)
    return ran


def test_faster_whisper_picked_by_auto_gives_way_to_openai_whisper(monkeypatch, caplog):
    ran = _transcribing(monkeypatch, fails={"faster"})
    args = SimpleNamespace(**vars(_args("faster")), whisper_backend_auto=True)
    with caplog.at_level(logging.WARNING):
        segments, lang = voxa.transcribe_whisper(args, "a.wav", "cuda", logging.getLogger())
    assert ran == ["faster", "openai"] and lang == "en"
    assert args.whisper_backend == "openai"       # what the signature and metrics now say
    assert "faster-whisper failed" in caplog.text


def test_faster_whisper_asked_for_by_name_fails_as_before(monkeypatch):
    ran = _transcribing(monkeypatch, fails={"faster"})
    args = SimpleNamespace(**vars(_args("faster")), whisper_backend_auto=False)
    with pytest.raises(RuntimeError):
        voxa.transcribe_whisper(args, "a.wav", "cuda", logging.getLogger())
    assert ran == ["faster"]


def test_openai_whisper_runs_once(monkeypatch):
    ran = _transcribing(monkeypatch, fails=set())
    args = SimpleNamespace(**vars(_args("openai")), whisper_backend_auto=True)
    voxa.transcribe_whisper(args, "a.wav", "cpu", logging.getLogger())
    assert ran == ["openai"]


def test_a_dry_run_names_the_backend_auto_picked(gpu, tmp_path, monkeypatch, capsys):
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"x" * 10)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(voxa, "_check_runtime_deps", lambda: True)
    monkeypatch.setattr(voxa, "_check_external_tools", lambda: True)
    monkeypatch.setattr(voxa.sys, "argv", ["voxa", str(video), "--dry-run", "--target_lang",
                                           "az", "--whisper-backend", "auto",
                                           "--env-file", str(tmp_path / "none.env")])
    asyncio.run(voxa.main())
    assert "whisper turbo (faster backend)" in capsys.readouterr().out


def test_metrics_name_the_backend_that_ran():
    report = voxa.RunMetrics().report(0, SimpleNamespace(whisper_model="turbo",
                                                         whisper_backend="faster"))
    assert report["whisper_backend"] == "faster"


def test_the_console_says_whether_faster_whisper_is_installed(monkeypatch):
    srv = pytest.importorskip("voxa_server")
    monkeypatch.setattr(voxa, "_has_module", lambda name: name == "faster_whisper")
    assert srv.build_options()["fasterWhisper"] is True
    monkeypatch.setattr(voxa, "_has_module", lambda name: False)
    assert srv.build_options()["fasterWhisper"] is False


# ── faster-whisper hears decoded audio, not a path ──
# faster-whisper 1.2.1 decodes a path with PyAV and passes av.open() a metadata_errors argument
# that PyAV 19 no longer takes: every path failed, and the quality gate's checks failed quietly.

def test_faster_whisper_gets_the_audio_decoded_not_the_path(monkeypatch):
    heard = []

    class Model:
        def transcribe(self, audio, **kwargs):
            heard.append((audio, kwargs))
            return iter([]), SimpleNamespace(language="en")

    monkeypatch.setattr(voxa, "_audio_for_faster", lambda path: ("decoded", str(path)))
    voxa._FasterFromAudio(Model()).transcribe("clip.wav", language="tr", word_timestamps=True)
    assert heard == [(("decoded", "clip.wav"), {"language": "tr", "word_timestamps": True})]


def test_the_gate_and_the_run_on_check_get_a_model_that_decodes(monkeypatch):
    class WhisperModel:
        def __init__(self, name, device, compute_type):
            self.name = name

    monkeypatch.setitem(voxa.sys.modules, "faster_whisper",
                        SimpleNamespace(WhisperModel=WhisperModel))
    monkeypatch.setattr(voxa, "_gate_asr_model", None)
    model = voxa._get_gate_asr("small")
    assert isinstance(model, voxa._FasterFromAudio) and model.model.name == "small"


def test_audio_for_faster_is_16_khz_mono_float(tmp_path):
    if voxa.whisper is None or not voxa.shutil.which("ffmpeg"):
        pytest.skip("needs openai-whisper and FFmpeg")
    import numpy as np
    import soundfile as sf
    path = tmp_path / "tone.wav"
    t = np.arange(int(1.5 * 24000)) / 24000
    sf.write(str(path), np.stack([np.sin(2 * np.pi * 440 * t)] * 2, axis=1) * 0.3, 24000)
    audio = voxa._audio_for_faster(path)
    assert audio.dtype == np.float32 and audio.ndim == 1
    assert abs(len(audio) - 24000) <= 16      # 1.5 s at 16 kHz
