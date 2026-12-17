"""Gemini TTS (--tts gemini): the request, the retries, the audio, and its place in a run.
Nothing here reaches Google: requests.post is replaced by a recording fake."""
import asyncio
import base64
import io
import json
import wave
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

import voxa

SECRET = "AIza-test-key-not-real"


def _wav_bytes(seconds=1.0, rate=24000):
    buf = io.BytesIO()
    tone = (0.3 * np.sin(2 * np.pi * 220 * np.arange(int(rate * seconds)) / rate))
    sf.write(buf, tone.astype("float32"), rate, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def _audio_reply(audio=None, mime="audio/wav"):
    data = base64.b64encode(audio if audio is not None else _wav_bytes()).decode()
    return {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": mime,
                                                                  "data": data}}]}}]}


class _Resp:
    def __init__(self, status, body):
        self.status_code, self._body, self.reason = status, body, "reason"

    def json(self):
        if self._body is None:
            raise ValueError("not JSON")
        return self._body


class _Post:
    """requests.post that answers from a script of replies and records every request."""

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, url, json=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture
def post(monkeypatch):
    fake = _Post()
    monkeypatch.setattr(voxa, "requests", SimpleNamespace(post=fake,
                                                          RequestException=OSError))
    return fake


def _speak(post, *replies, **kwargs):
    post.replies = list(replies)
    waits = []
    audio = voxa.gemini_speak("Salam!", "Charon", "gemini-3.8-flash-tts", "az", SECRET,
                              sleep=waits.append, **kwargs)
    return audio, waits


# ── the request ──

def test_a_line_is_asked_for_in_its_voice_language_and_model(post):
    audio, waits = _speak(post, _Resp(200, _audio_reply()))
    assert audio[:4] == b"RIFF" and waits == []
    call = post.calls[0]
    assert call["url"].endswith("/models/gemini-3.8-flash-tts:generateContent")
    config = call["json"]["generationConfig"]
    assert config["responseModalities"] == ["AUDIO"]
    assert config["speechConfig"]["languageCode"] == "az"
    assert config["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Charon"
    assert call["json"]["contents"][0]["parts"][0]["text"] == "Salam!"


def test_the_key_travels_in_a_header_and_nowhere_else(post):
    _speak(post, _Resp(200, _audio_reply()))
    call = post.calls[0]
    assert call["headers"] == {"x-goog-api-key": SECRET}
    assert SECRET not in call["url"] and SECRET not in json.dumps(call["json"])


def test_no_language_leaves_it_to_the_model(post):
    post.replies = [_Resp(200, _audio_reply())]
    voxa.gemini_speak("Hi", "Kore", "m", None, SECRET, sleep=lambda s: None)
    assert "languageCode" not in post.calls[0]["json"]["generationConfig"]["speechConfig"]


# ── the answer ──

def test_raw_pcm_gets_a_wav_header_at_the_rate_it_names(post):
    pcm = (np.zeros(16000, dtype=np.int16)).tobytes()
    audio, _ = _speak(post, _Resp(200, _audio_reply(pcm, "audio/L16;codec=pcm;rate=16000")))
    with wave.open(io.BytesIO(audio)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()) == \
            (16000, 1, 2, 16000)


def test_an_answer_without_audio_is_empty_so_the_line_is_voiced_again(post):
    blocked = {"candidates": [{"finishReason": "OTHER", "content": {"parts": []}}]}
    audio, _ = _speak(post, _Resp(200, blocked))
    assert audio == b""


def test_a_busy_api_is_asked_again_after_the_delay_it_names(post):
    busy = {"error": {"code": 429, "message": "quota", "details": [
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "42s"}]}}
    audio, waits = _speak(post, _Resp(429, busy), _Resp(503, {"error": {"message": "x"}}),
                          _Resp(200, _audio_reply()))
    assert audio[:4] == b"RIFF"
    assert waits == [43.0, 4.0]                # its 42 s (and a second), then the backoff


def test_a_dropped_connection_is_asked_again(post):
    audio, waits = _speak(post, OSError("reset"), _Resp(200, _audio_reply()))
    assert audio[:4] == b"RIFF" and len(waits) == 1


def test_a_refusal_stops_at_once_with_the_reason_and_not_the_key(post):
    bad = {"error": {"code": 400, "message": "No matching speaker voice found for name: Nobody"}}
    with pytest.raises(voxa.TTSError) as e:
        _speak(post, _Resp(400, bad))
    assert "No matching speaker voice" in str(e.value) and SECRET not in str(e.value)
    assert len(post.calls) == 1


def test_an_api_that_stays_busy_gives_up_and_says_how_to_ask_slower(post):
    busy = _Resp(429, {"error": {"message": "quota"}})
    with pytest.raises(voxa.TTSError) as e:
        _speak(post, *[busy] * voxa.GEMINI_TTS_TRIES)
    assert "--tts-workers 1" in str(e.value)
    assert len(post.calls) == voxa.GEMINI_TTS_TRIES


@pytest.mark.parametrize("delay, attempt, wait", [
    ("42s", 0, 43.0), ("0.5s", 3, 1.5), ("600s", 0, voxa.GEMINI_MAX_WAIT_S),
    (None, 0, 2.0), (None, 2, 8.0), (None, 9, voxa.GEMINI_MAX_WAIT_S)])
def test_the_wait_before_asking_again(delay, attempt, wait):
    error = ({"details": [{"@type": "google.rpc.RetryInfo", "retryDelay": delay}]}
             if delay else {})
    assert voxa._gemini_retry_delay(error, attempt) == wait


# ── the key ──

def test_the_key_is_read_from_gemini_api_key_or_google_api_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    assert voxa.gemini_api_key() is None
    monkeypatch.setenv("GOOGLE_API_KEY", "g")
    assert voxa.gemini_api_key() == "g"
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert voxa.gemini_api_key() == "x"


def test_a_run_without_a_key_is_stopped_before_it_starts(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    args = SimpleNamespace(translator="google", tts="gemini", target_lang="az",
                           whisper_backend="openai", videos=[])
    assert any("GEMINI_API_KEY" in p for p in voxa.plan_blockers(args))
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert not any("Gemini" in p for p in voxa.plan_blockers(args))


def test_the_engine_without_a_key_says_where_to_get_one(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    args = SimpleNamespace(target_lang="az")
    with pytest.raises(voxa.TTSError) as e:
        asyncio.run(voxa._tts_gemini([], args, None, None, None, _logger()))
    assert "aistudio.google.com" in str(e.value)


# ── its place in Voxa ──

def _logger():
    import logging
    return logging.getLogger("test_gemini_tts")


def test_gemini_is_a_speech_engine():
    assert callable(voxa.TTS_PROVIDERS["gemini"]["synthesize"])


def test_its_voices_are_listed_with_their_character():
    voices = asyncio.run(voxa.voice_catalogue("gemini", "az"))
    assert len(voices) == len(voxa.GEMINI_VOICES) == 30
    charon = next(v for v in voices if v["id"] == "Charon")
    assert charon["style"] == "informative"
    assert voxa.DEFAULT_GEMINI_VOICE in voxa.GEMINI_VOICES


def test_only_a_gemini_run_carries_its_voice_in_the_synthesis_signature():
    base = dict(target_lang="az", no_stretch=False, detect_emotion=False, auto_rate=False,
                voice_sample=None, quality_gate=False, gate_model="tiny", openai_voice="alloy",
                openai_tts_model="gpt-4o-mini-tts", openai_tts_base_url=None,
                openai_tts_instructions="", gemini_voice="Charon",
                gemini_tts_model="gemini-3.8-flash-tts")
    edge = voxa._stage_own_params("synthesis", SimpleNamespace(tts="edge", **base))
    assert "gemini_voice" not in edge and "gemini_tts_model" not in edge
    gemini = voxa._stage_own_params("synthesis", SimpleNamespace(tts="gemini", **base))
    other = voxa._stage_own_params("synthesis",
                                   SimpleNamespace(tts="gemini", **{**base,
                                                                    "gemini_voice": "Kore"}))
    assert gemini["gemini_voice"] == "Charon" and gemini != other


def test_the_dry_run_names_its_model_and_voice(tmp_path):
    args = SimpleNamespace(whisper_model="base", whisper_backend="openai", translator="google",
                           target_lang="az", llm_batch_size=25, speech_rate=15.0,
                           subtitles_only=False, tts="gemini", quality_gate=False,
                           gemini_tts_model="gemini-3.8-flash-tts", gemini_voice="Kore")
    plan = voxa.build_run_plan("clip.mp4", args, work_dir=tmp_path,
                               output_file=tmp_path / "out.mp4")
    assert any("gemini gemini-3.8-flash-tts / voice Kore" in line for line in plan)


def test_its_clips_are_cleared_when_a_run_changes():
    assert "gtts_*" in voxa._SYNTHESIS_ARTIFACT_GLOBS


def test_a_run_places_every_line_gemini_says(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", SECRET)
    said = []

    def fake_speak(text, voice, model, language, key, **kwargs):
        said.append((text, voice, model, language, key))
        return _wav_bytes(0.8)
    monkeypatch.setattr(voxa, "gemini_speak", fake_speak)
    monkeypatch.setattr(voxa, "_media_ms", lambda path: None)
    subs = [voxa.Subtitle(1, voxa.SubTime(0, 0, 0, 0), voxa.SubTime(0, 0, 1, 0), "Salam."),
            voxa.Subtitle(2, voxa.SubTime(0, 0, 1, 500), voxa.SubTime(0, 0, 2, 500), "Sağ ol.")]
    args = SimpleNamespace(target_lang="az", gemini_voice="Kore",
                           gemini_tts_model="gemini-3.8-flash-tts", diarize=False,
                           quality_gate=False, no_stretch=False, tts_workers=1, tts_price=None)
    concat, _ = asyncio.run(voxa._tts_gemini(subs, args, tmp_path, None, None, _logger()))
    assert [s[0] for s in said] == ["Salam.", "Sağ ol."]
    assert {s[1:] for s in said} == {("Kore", "gemini-3.8-flash-tts", "az", SECRET)}
    assert len([c for c in concat if "gtts_put_" in c]) == 2


# ── In the console ───────────────────────────────────────

@pytest.fixture
def console(tmp_path, monkeypatch):
    """voxa_server with a fresh settings file and .env, and the command a job would run."""
    import voxa_server as srv
    monkeypatch.setattr(srv, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(srv, "ENV_FILE", str(tmp_path / ".env"))
    monkeypatch.setattr(srv, "read_settings", lambda: {})
    monkeypatch.setattr(srv, "WORKSPACE", tmp_path / "workspace")   # job history goes here
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    ran = {}

    async def launch(*cmd, **kwargs):
        ran["cmd"] = list(cmd)
        raise OSError("not launched in a test")
    monkeypatch.setattr(srv.asyncio, "create_subprocess_exec", launch)

    def command(**config):
        job = srv.Job(id="j", file_name="v.mp4", work_dir=tmp_path, config=srv.JobConfigModel(
            targetLang="az", translator="google", **{"tts": "gemini", **config}))
        asyncio.run(srv._run_job(job))
        return ran["cmd"]
    return SimpleNamespace(srv=srv, command=command)


@pytest.fixture
def client(console):
    from fastapi.testclient import TestClient
    srv = console.srv
    srv.app.dependency_overrides[srv.require_local] = lambda: None
    try:
        yield TestClient(srv.app)
    finally:
        srv.app.dependency_overrides.pop(srv.require_local, None)


def test_a_console_job_speaks_in_the_gemini_voice_and_model_it_chose(console):
    cmd = console.command(geminiVoice="Kore", geminiTtsModel="gemini-3.8-flash-lite-tts")
    assert cmd[cmd.index("--tts") + 1] == "gemini"
    assert cmd[cmd.index("--gemini-voice") + 1] == "Kore"
    assert cmd[cmd.index("--gemini-tts-model") + 1] == "gemini-3.8-flash-lite-tts"
    plain = console.command()
    assert "--gemini-voice" not in plain and "--gemini-tts-model" not in plain
    edge = console.command(tts="edge", geminiVoice="Kore")
    assert "--gemini-voice" not in edge


@pytest.mark.parametrize("field, value", [("geminiVoice", "kore; rm -rf /"),
                                          ("geminiVoice", "--translation"),
                                          ("geminiTtsModel", "../../models")])
def test_a_voice_or_model_is_a_name_and_nothing_else(console, field, value):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        console.srv.JobConfigModel(targetLang="az", translator="google", tts="gemini",
                                   **{field: value})


def test_a_gemini_job_waits_for_its_key_but_subtitles_do_not(console, monkeypatch):
    srv = console.srv
    config = srv.JobConfigModel(targetLang="az", translator="google", tts="gemini")
    assert "Settings → Speech" in srv.engine_problem(config)
    subtitles = srv.JobConfigModel(targetLang="az", translator="google", tts="gemini",
                                   subtitlesOnly=True)
    assert srv.engine_problem(subtitles) is None
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert srv.engine_problem(config) is None


def test_the_console_learns_gemini_voices_and_models(console):
    options = console.srv.options()
    assert {v["id"] for v in options["geminiVoices"]} == set(voxa.GEMINI_VOICES)
    assert all(v["style"] for v in options["geminiVoices"])
    assert options["geminiDefaultVoice"] == voxa.DEFAULT_GEMINI_VOICE
    assert options["geminiTtsModels"][0]["id"] == voxa.DEFAULT_GEMINI_TTS_MODEL
    engine = next(e for e in options["ttsEngines"] if e["id"] == "gemini")
    assert engine["label"] == "Gemini" and engine["available"] is True


def test_the_voices_page_lists_gemini_voices_to_choose_not_to_hear(client):
    reply = client.get("/api/voices", params={"engine": "gemini", "lang": "az"}).json()
    assert len(reply["voices"]) == 30 and reply["listen"] is False


def test_the_gemini_key_is_kept_under_speech_and_masked(client, console):
    status = client.get("/api/keys").json()
    assert status["speech"] == [{"provider": "gemini", "envKey": "GEMINI_API_KEY",
                                 "hasKey": False, "masked": None, "source": None}]
    assert all(k["provider"] != "gemini" for k in status["keys"])   # not a translator
    saved = client.put("/api/keys/gemini", json={"value": SECRET}).json()
    gemini = saved["speech"][0]
    assert gemini["hasKey"] is True and SECRET not in json.dumps(saved)
    import os
    assert os.environ["GEMINI_API_KEY"] == SECRET
    assert "GEMINI_API_KEY=" in open(console.srv.ENV_FILE, encoding="utf-8").read()
    cleared = client.delete("/api/keys/gemini").json()
    assert cleared["speech"][0]["hasKey"] is False and "GEMINI_API_KEY" not in os.environ


def test_testing_the_gemini_key_asks_google_for_a_model_with_the_key_in_a_header(
        client, console, monkeypatch):
    import urllib.error
    import urllib.request
    asked = []

    class _Reply:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def urlopen(request, timeout=None):
        asked.append(request)
        if request.get_header("X-goog-api-key") == "bad":
            raise urllib.error.HTTPError(request.full_url, 400, "Bad", {}, io.BytesIO(
                b'{"error": {"message": "API key not valid. Please pass a valid API key."}}'))
        return _Reply()
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert client.post("/api/providers/gemini/test").json()["error"] == "No API key set."
    monkeypatch.setenv("GEMINI_API_KEY", SECRET)
    assert client.post("/api/providers/gemini/test").json()["ok"] is True
    assert asked[-1].get_header("X-goog-api-key") == SECRET and SECRET not in asked[-1].full_url
    assert asked[-1].full_url.endswith(f"/models/{voxa.DEFAULT_GEMINI_TTS_MODEL}")
    monkeypatch.setenv("GEMINI_API_KEY", "bad")
    reply = client.post("/api/providers/gemini/test").json()
    assert reply["ok"] is False and "API key not valid" in reply["error"]


def test_a_job_can_be_given_another_gemini_voice_but_not_a_made_up_one(console, client):
    srv = console.srv
    job = srv.Job(id="gem1", file_name="v.mp4", work_dir=console.srv.WORKSPACE,
                  config=srv.JobConfigModel(targetLang="az", translator="google", tts="gemini"))
    job.status = "done"
    srv.JOBS["gem1"] = job
    try:
        ok = client.put("/api/jobs/gem1/voices", json={"voice": "Puck"})
        assert ok.status_code == 200 and srv.JOBS["gem1"].config.geminiVoice == "Puck"
        bad = client.put("/api/jobs/gem1/voices", json={"speakers": {"SPEAKER_00": "Nobody"}})
        assert bad.status_code == 422
    finally:
        srv.JOBS.pop("gem1", None)
