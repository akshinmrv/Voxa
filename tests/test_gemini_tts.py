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
