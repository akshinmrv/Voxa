"""GigaAM as Voxa's transcriber: what its worker sends back is cut into Whisper-sized segments,
the video's language chooses between it and Whisper, and its model download is whole or not
at all. No GigaAM is needed: its worker is replaced, or loaded without its engine."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import voxa
import voxa_engines as ve


def _words(*spec):
    """[word, start, end] triples from (word, start) pairs, each word lasting 0.3 s."""
    return [[w, s, round(s + 0.3, 3)] for w, s in spec]


# ── Cutting GigaAM's pieces into segments ────────────────
def test_a_piece_is_cut_where_its_sentences_end():
    piece = {"start": 0.0, "end": 4.0, "text": "Salam. Necəsən? Yaxşıyam!", "words": _words(
        ("Salam.", 0.0), ("Necəsən?", 0.5), ("Yaxşıyam!", 1.0))}
    out = voxa.split_at_sentences([piece])
    assert [s["text"] for s in out] == ["Salam.", "Necəsən?", "Yaxşıyam!"]
    assert out[1] == {"start": 0.5, "end": 0.8, "text": "Necəsən?", "no_speech_prob": 0.0}


def test_a_piece_is_cut_where_the_speaker_pauses():
    piece = {"start": 0.0, "end": 3.0, "text": "bir iki üç", "words": _words(
        ("bir", 0.0), ("iki", 0.35), ("üç", 1.5))}           # 0.85 s of silence before üç
    assert [s["text"] for s in voxa.split_at_sentences([piece])] == ["bir iki", "üç"]


def test_a_long_sentence_is_cut_at_a_comma_once_it_is_long():
    words = _words(*[(f"söz{i}," if i in (3, 30) else f"söz{i}", i * 0.4) for i in range(40)])
    out = voxa.split_at_sentences([{"start": 0, "end": 16, "text": "", "words": words}],
                                  max_duration=10.0)
    # The comma after 1.5 s is kept inside; the one after 12 s ends the segment.
    assert [s["text"].split()[-1] for s in out] == ["söz30,", "söz39"]
    assert out[0]["start"] == 0.0 and out[1]["start"] == 12.4


def test_closing_quotes_and_brackets_still_end_a_sentence():
    piece = {"start": 0, "end": 2, "text": "", "words": _words(
        ("«Gəl!»", 0.0), ("(bəli.)", 0.4), ("son", 0.8))}
    assert [s["text"] for s in voxa.split_at_sentences([piece])] == ["«Gəl!»", "(bəli.)", "son"]


def test_a_piece_without_word_timings_is_kept_whole():
    out = voxa.split_at_sentences([{"start": 1.0, "end": 2.0, "text": " Bir. İki. ",
                                    "words": []},
                                   {"start": 3.0, "end": 4.0, "text": "  ", "words": []}])
    assert out == [{"start": 1.0, "end": 2.0, "text": "Bir. İki.", "no_speech_prob": 0.0}]


def test_the_segments_merge_into_lines_like_whispers():
    piece = {"start": 0, "end": 3, "text": "", "words": _words(
        ("Bu", 0.0), ("gün", 0.35), ("hava", 0.7), ("gözəldir.", 1.05), ("Gedək", 1.4))}
    merged = voxa.merge_segments_into_sentences(voxa.split_at_sentences([piece]))
    assert [m["text"] for m in merged] == ["Bu gün hava gözəldir.", "Gedək"]


# ── GigaAM or Whisper ────────────────────────────────────
class FakeWorker:
    """GigaAM's worker as the transcriber sees it: it loads, then writes its pieces."""
    made = []

    def __init__(self, engine_id, log_path=None):
        self.requests, self.closed = [], False
        FakeWorker.made.append(self)

    def start(self, on_progress=None, **options):
        self.options = options
        for done in (0.5, 1.0):
            on_progress(done)
        return {"ok": True, "device": "cpu", "languages": list(ve.get("gigaam").languages)}

    def request(self, **payload):
        self.requests.append(payload)
        Path(payload["output"]).write_text(json.dumps([
            {"start": 0.0, "end": 1.2, "text": "Salam. Dünya", "words": _words(
                ("Salam.", 0.0), ("Dünya", 0.5))}]), encoding="utf-8")
        return {"ok": True, "segments": 1, "seconds": 1.2}

    def close(self):
        self.closed = True


@pytest.fixture
def transcriber(tmp_path, monkeypatch):
    FakeWorker.made = []
    monkeypatch.setattr(ve, "Worker", FakeWorker)
    whisper = []
    monkeypatch.setattr(voxa, "transcribe_audio", lambda path, model, backend, device,
                        language=None: whisper.append((model, backend, language)) or
                        ([{"start": 0, "end": 1, "text": "Merhaba"}], language))
    heard = []
    monkeypatch.setattr(voxa, "whisper_language", lambda path, model, device:
                        heard.append((path, model)) or {"az": 0.81, "tr": 0.15})
    args = SimpleNamespace(whisper_model="small", source_lang=None, device="auto",
                           max_sentence_duration=10.0)
    return SimpleNamespace(args=args, whisper=whisper, heard=heard, work=tmp_path)


class Said:
    """A logger that keeps what it's told."""
    def __init__(self):
        self.text = ""

    def info(self, message):
        self.text += message + "\n"
    warning = info


def _run(t):
    t.said = Said()
    return voxa.transcribe_gigaam("speech.wav", t.args, t.work, "cpu", t.said)


def test_a_language_gigaam_knows_is_transcribed_by_gigaam(transcriber):
    transcriber.args.source_lang = "kk"
    segments, language = _run(transcriber)
    assert language == "kk" and transcriber.heard == [] and transcriber.whisper == []
    worker = FakeWorker.made[0]
    assert worker.requests[0]["language"] == "kk" and worker.closed
    assert [s["text"] for s in segments] == ["Salam.", "Dünya"]
    assert "Downloading the GigaAM model" in transcriber.said.text


def test_without_a_source_language_whisper_listens_first(transcriber):
    segments, language = _run(transcriber)
    assert transcriber.heard == [("speech.wav", "small")] and language == "az"
    assert FakeWorker.made[0].requests[0]["language"] == "az"


def test_a_language_gigaam_doesnt_know_goes_to_whisper(transcriber):
    transcriber.args.source_lang = "tr"
    segments, language = _run(transcriber)
    assert FakeWorker.made == [] and transcriber.whisper == [("small", "openai", "tr")]
    assert segments == [{"start": 0, "end": 1, "text": "Merhaba"}]
    said = transcriber.said.text
    assert "GigaAM doesn't know 'tr'" in said and "--source-lang" not in said


def test_whisper_listens_to_the_audio_its_given_to_listen_to(transcriber):
    transcriber.said = Said()
    voxa.transcribe_gigaam("clean.wav", transcriber.args, transcriber.work, "cpu",
                           transcriber.said, listen_path="original.wav")
    assert transcriber.heard == [("original.wav", "small")]
    assert FakeWorker.made[0].requests[0]["input"] == "clean.wav"


def test_azerbaijani_whisper_hears_as_turkish_goes_to_gigaam(transcriber, monkeypatch):
    monkeypatch.setattr(voxa, "whisper_language", lambda *a: {"tr": 0.54, "az": 0.43})
    segments, language = _run(transcriber)
    assert language == "az" and FakeWorker.made and transcriber.whisper == []
    assert "'az', which Whisper can take for 'tr'" in transcriber.said.text


@pytest.mark.parametrize("probs, expected", [
    ({"az": 0.65, "tr": 0.31}, "az"),
    ({"tr": 0.54, "az": 0.43}, "az"),          # Whisper base, on Azerbaijani it had denoised
    ({"tr": 0.80, "az": 0.20}, "az"),
    ({"tr": 0.81, "az": 0.19}, "tr"),
    ({"tr": 1.00, "az": 0.00}, "tr"),          # Turkish speech, every model
    ({"uk": 0.60, "ru": 0.35}, "uk"),          # no other language is taken for one it knows
    ({"en": 0.99}, "en"),
])
def test_which_language_is_chosen_from_what_whisper_heard(probs, expected):
    assert voxa.choose_language(probs, ve.get("gigaam").languages) == expected


def test_a_guess_gigaam_cant_use_says_how_to_correct_it(transcriber, monkeypatch):
    monkeypatch.setattr(voxa, "whisper_language", lambda *a: {"tr": 0.95, "az": 0.03})
    _run(transcriber)
    assert transcriber.whisper == [("small", "openai", "tr")]
    assert "say which with --source-lang" in transcriber.said.text


def test_the_worker_closes_when_transcribing_fails(transcriber, monkeypatch):
    def fail(self, **payload):
        raise ve.EngineError("GigaAM: RuntimeError: out of memory")
    monkeypatch.setattr(FakeWorker, "request", fail)
    transcriber.args.source_lang = "az"
    with pytest.raises(ve.EngineError, match="out of memory"):
        _run(transcriber)
    assert FakeWorker.made[0].closed


def test_whisper_listens_in_stretches_spread_over_the_audio(monkeypatch):
    step = 16000 * 30
    audio = np.concatenate([np.full(step, i, np.float32) for i in range(7)])
    heard = []

    class Model:
        dims, device = SimpleNamespace(n_mels=80), "cpu"

        def detect_language(self, mel):
            heard.append(int(mel[0]))
            # The intro sounds Turkish; the speech after it, Azerbaijani.
            return None, ({"tr": 0.9, "az": 0.1} if mel[0] == 0 else {"tr": 0.3, "az": 0.7})

    fake = SimpleNamespace(load_audio=lambda path: audio, pad_or_trim=lambda a: a,
                           log_mel_spectrogram=lambda a, n_mels: SimpleNamespace(
                               to=lambda device: a), audio=SimpleNamespace(N_SAMPLES=step))
    monkeypatch.setattr(voxa, "whisper", fake)
    monkeypatch.setattr(voxa, "_load_whisper", lambda name, device: Model())
    probs = voxa.whisper_language("a.wav", "base", "cpu")
    assert heard == [0, 3, 6]
    assert probs["az"] == pytest.approx(0.5) and probs["tr"] == pytest.approx(0.5)


# ── Before a run ─────────────────────────────────────────
def test_gigaam_must_be_installed_unless_subtitles_stand_in(tmp_path, monkeypatch):
    monkeypatch.setenv("VOXA_ENGINES_DIR", str(tmp_path))
    args = SimpleNamespace(whisper_backend="gigaam", subtitles=None)
    assert "voxa engines install gigaam" in voxa._transcriber_problems(args)[0]
    assert voxa._transcriber_problems(SimpleNamespace(whisper_backend="gigaam",
                                                      subtitles="s.srt")) == []
    assert voxa._transcriber_problems(SimpleNamespace(whisper_backend="openai",
                                                      subtitles=None)) == []
    monkeypatch.setattr(ve, "is_installed", lambda engine_id: True)
    assert voxa._transcriber_problems(args) == []


def test_the_source_language_changes_the_transcript_only_when_given():
    base = SimpleNamespace(whisper_model="base", whisper_backend="openai", subtitles=None)
    unset = SimpleNamespace(**vars(base), source_lang=None)
    given = SimpleNamespace(**vars(base), source_lang="az")
    assert voxa.stage_signature("transcription", base) == \
        voxa.stage_signature("transcription", unset)
    assert voxa.stage_signature("transcription", given) != \
        voxa.stage_signature("transcription", unset)


def test_a_run_without_gigaam_stops_before_a_workspace(tmp_path, monkeypatch, capsys):
    import asyncio
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"x" * 10)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VOXA_ENGINES_DIR", str(tmp_path / "engines"))
    monkeypatch.setattr(voxa, "_check_runtime_deps", lambda: True)
    monkeypatch.setattr(voxa, "_check_external_tools", lambda: True)
    monkeypatch.setattr(voxa.sys, "argv", ["voxa", str(video), "--target_lang", "en",
                                           "--whisper-backend", "gigaam", "--source-lang", "AZ",
                                           "--env-file", str(tmp_path / "none.env")])
    assert asyncio.run(voxa.main()) == 1
    assert "voxa engines install gigaam" in capsys.readouterr().out
    assert not (tmp_path / "talk_work").exists()


def test_the_dry_run_names_the_transcriber():
    from pathlib import Path as P
    args = SimpleNamespace(
        whisper_model="turbo", whisper_backend="gigaam", translator="google",
        target_lang="en", llm_batch_size=25, speech_rate=15.0, subtitles_only=False,
        tts="edge", openai_tts_model="gpt-4o-mini-tts", openai_voice="alloy",
        openai_tts_base_url=None, openai_tts_instructions="", openai_api_key=None,
        voice_sample=None, quality_gate=False, gate_model="tiny", fallback_translator=None,
        translation_prompt=None, max_sentence_duration=10.0, no_speech_threshold=0.6,
        parallel=False, no_stretch=False, detect_emotion=False, auto_rate=False)
    plan = "\n".join(voxa.build_run_plan("v.mp4", args, work_dir=P("w"),
                                         output_file=P("o.mp4")))
    assert "gigaam (whisper turbo for a language it doesn't know)" in plan


# ── The worker's download ────────────────────────────────
def _worker_module():
    spec = importlib.util.spec_from_file_location("gigaam_worker",
                                                  ve.WORKERS_DIR / "gigaam_worker.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_model_downloads_whole_saying_how_far_it_has_got(tmp_path):
    source = tmp_path / "model.ckpt"
    source.write_bytes(b"x" * (3 << 20))
    target = tmp_path / "cache" / "model.ckpt"
    said = []
    _worker_module().download(source.as_uri(), str(target), said.append)
    assert target.read_bytes() == source.read_bytes()
    assert not (tmp_path / "cache" / "model.ckpt.part").exists()
    assert said and said[-1] == {"progress": 1.0}
    _worker_module().download("file:///nowhere", str(target), said.append)  # cached: no fetch


def test_a_download_that_stops_leaves_no_model(tmp_path, monkeypatch):
    worker = _worker_module()

    class Short:
        def __init__(self):
            self.left = [b"x" * 100]

        def info(self):
            return {"Content-Length": "1000"}

        def read(self, n):
            return self.left.pop() if self.left else b""

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False
    monkeypatch.setattr(worker.urllib.request, "urlopen", lambda url, timeout: Short())
    target = tmp_path / "model.ckpt"
    with pytest.raises(IOError, match="stopped at 100 of 1000 bytes"):
        worker.download("https://example.invalid/m.ckpt", str(target), lambda m: None)
    assert list(tmp_path.iterdir()) == []


def test_the_checksum_is_streamed(tmp_path):
    import hashlib
    path = tmp_path / "f"
    path.write_bytes(b"GigaAM" * 400000)
    assert _worker_module()._md5(str(path)) == hashlib.md5(path.read_bytes()).hexdigest()


# ── In the console ───────────────────────────────────────
@pytest.fixture
def console(tmp_path, monkeypatch):
    """voxa_server with no engine installed, and the command a job would run, caught."""
    import asyncio

    import voxa_server as srv
    monkeypatch.setenv("VOXA_ENGINES_DIR", str(tmp_path / "engines"))
    monkeypatch.setattr(srv, "read_settings", lambda: {})
    ran = {}

    async def launch(*cmd, **kwargs):
        ran["cmd"] = list(cmd)
        raise OSError("not launched in a test")
    monkeypatch.setattr(srv.asyncio, "create_subprocess_exec", launch)

    def command(**config):
        job = srv.Job(id="j", file_name="v.mp4", work_dir=tmp_path, config=srv.JobConfigModel(
            targetLang="en", translator="google", tts="edge", **config))
        asyncio.run(srv._run_job(job))
        return ran["cmd"]
    return SimpleNamespace(srv=srv, command=command)


def test_a_console_job_transcribes_with_gigaam_in_the_language_given(console):
    cmd = console.command(transcriber="gigaam", sourceLang="az")
    assert cmd[cmd.index("--whisper-backend") + 1] == "gigaam"
    assert cmd[cmd.index("--source-lang") + 1] == "az"
    # Whisper: voxa picks faster-whisper on a CUDA GPU, else openai-whisper (audit F-04).
    plain = console.command()
    assert plain[plain.index("--whisper-backend") + 1] == "auto"
    assert "--source-lang" not in plain
    # The language helps Whisper too.
    whisper = console.command(sourceLang="tr")
    assert whisper[whisper.index("--whisper-backend") + 1] == "auto"
    assert "--source-lang" in whisper


def test_a_source_language_is_a_language_code(console):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        console.srv.JobConfigModel(targetLang="en", translator="google", tts="edge",
                                   sourceLang="az; rm -rf")


def test_a_gigaam_job_waits_for_gigaam_even_for_subtitles(console, monkeypatch):
    srv = console.srv
    config = srv.JobConfigModel(targetLang="en", translator="google", tts="edge",
                                transcriber="gigaam", subtitlesOnly=True)
    assert "GigaAM Multilingual isn't installed" in srv.engine_problem(config)
    assert srv.engine_problem(srv.JobConfigModel(targetLang="en", translator="google",
                                                 tts="edge", subtitlesOnly=True)) is None
    monkeypatch.setattr(ve, "is_installed", lambda engine_id: True)
    assert srv.engine_problem(config) is None


def test_the_console_learns_whether_gigaam_is_there_and_what_it_knows(console, monkeypatch):
    options = console.srv.options()
    assert options["gigaamAvailable"] is False and "az" in options["gigaamLanguages"]
    monkeypatch.setattr(ve, "is_installed", lambda engine_id: engine_id == "gigaam")
    assert console.srv.options()["gigaamAvailable"] is True


def test_gigaam_can_be_the_default_transcriber(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import voxa_server as srv
    monkeypatch.setattr(srv, "SETTINGS_FILE", tmp_path / "settings.json")
    srv.app.dependency_overrides[srv.require_local] = lambda: None
    try:
        client = TestClient(srv.app)
        assert client.get("/api/settings").json()["defaultTranscriber"] == "whisper"
        saved = client.put("/api/settings", json={"defaultTranscriber": "gigaam"}).json()
        assert saved["defaultTranscriber"] == "gigaam" and saved["defaultTts"] == "edge"
        assert client.get("/api/settings").json()["defaultTranscriber"] == "gigaam"
        assert client.put("/api/settings",
                          json={"defaultTranscriber": "vosk"}).status_code == 422
    finally:
        srv.app.dependency_overrides.pop(srv.require_local, None)
