"""Offline dubs and the free services (audit WP-07): --offline stops a run that would need the
internet before it starts, and the console asks whether Google and Edge work from here before
a dub. Nothing here reaches a network."""
import asyncio
import os
from types import SimpleNamespace

import pytest

import voxa


def _args(**over):
    base = dict(offline=True, translator="ollama", translation=None, tts="piper",
                subtitles_only=False, openai_tts_base_url=None, videos=["talk.mp4"],
                subtitles=None, whisper_backend="openai", whisper_model="small",
                target_lang="de")
    base.update(over)
    return SimpleNamespace(**base)


@pytest.fixture
def on_disk(monkeypatch, tmp_path):
    """Whisper's models and Piper's German voice are on this (pretend) computer."""
    monkeypatch.setattr(voxa, "_whisper_on_disk", lambda name: True)
    monkeypatch.setattr(voxa.Path, "home", lambda: tmp_path)
    (tmp_path / ".piper_models").mkdir()
    (tmp_path / ".piper_models" / "de_DE-thorsten-medium.onnx").write_bytes(b"x")
    return tmp_path


# ── --offline ──

def test_a_local_run_has_nothing_in_its_way(on_disk):
    assert voxa.offline_problems(_args()) == []
    assert voxa.offline_problems(_args(offline=False, translator="google", tts="edge")) == []


@pytest.mark.parametrize("over, says", [
    ({"translator": "google"}, "google translates over the internet"),
    ({"translator": "openai"}, "openai translates over the internet"),
    ({"tts": "edge"}, "edge speaks over the internet"),
    ({"tts": "gemini"}, "gemini speaks over the internet"),
    ({"tts": "openai"}, "openai speaks over the internet"),
    ({"videos": ["https://youtu.be/x"]}, "a video from a link"),
])
def test_what_needs_the_internet_is_named_with_what_to_use_instead(on_disk, over, says):
    problems = voxa.offline_problems(_args(**over))
    assert len(problems) == 1 and says in problems[0]


def test_given_lines_and_a_speech_server_on_this_computer_are_fine(on_disk):
    assert voxa.offline_problems(_args(translator="google", translation="lines.json")) == []
    assert voxa.offline_problems(_args(tts="openai",
                                       openai_tts_base_url="http://127.0.0.1:8004/v1")) == []
    assert voxa.offline_problems(_args(tts="edge", subtitles_only=True)) == []


def test_models_not_on_this_computer_yet_are_named(on_disk, monkeypatch):
    monkeypatch.setattr(voxa, "_whisper_on_disk", lambda name: False)
    (on_disk / ".piper_models" / "de_DE-thorsten-medium.onnx").unlink()
    problems = voxa.offline_problems(_args())
    assert any("Whisper small isn't on this computer" in p for p in problems)
    assert any("Piper's de_DE-thorsten voice" in p for p in problems)
    assert voxa.offline_problems(_args(subtitles="subs.srt", tts="chatterbox")) == []


def test_an_offline_run_turns_off_what_would_go_online(tmp_path, monkeypatch, capsys):
    for name in voxa.OFFLINE_ENV:
        monkeypatch.delenv(name, raising=False)
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"x" * 10)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(voxa, "_check_runtime_deps", lambda: True)
    monkeypatch.setattr(voxa, "_check_external_tools", lambda: True)
    monkeypatch.setattr(voxa.sys, "argv", ["voxa", str(video), "--target_lang", "de",
                                           "--offline", "--env-file", str(tmp_path / "x.env")])
    assert asyncio.run(voxa.main()) == 1                   # google and edge, the defaults
    out = capsys.readouterr().out
    assert "google translates over the internet" in out and "edge speaks" in out
    assert all(os.environ.get(name) == "1" for name in voxa.OFFLINE_ENV)
    assert not (tmp_path / "talk_work").exists()


# ── the services' check ──

class TooManyRequests(Exception):
    pass


def test_google_turning_the_network_away_is_told_apart(monkeypatch):
    class Refusing:
        def __init__(self, source, target):
            pass

        def translate(self, text):
            raise TooManyRequests("Server Error: You made too many requests to the server")
    monkeypatch.setattr(voxa, "GoogleTranslator", Refusing)
    assert voxa.service_check("google", "az")["reason"] == "refused"

    class Working(Refusing):
        def translate(self, text):
            return "Sabahınız xeyir"
    monkeypatch.setattr(voxa, "GoogleTranslator", Working)
    assert voxa.service_check("google", "az") == {"ok": True, "reason": None, "detail": ""}


def test_a_check_into_english_starts_from_another_language(monkeypatch):
    asked = []

    class Echo:
        def __init__(self, source, target):
            self.source = source

        def translate(self, text):
            asked.append((self.source, text))
            return "Good morning"
    monkeypatch.setattr(voxa, "GoogleTranslator", Echo)
    assert voxa.service_check("google", "en")["ok"] is True
    assert asked == [("es", "Buenos días")]


def test_edge_is_asked_to_speak_the_language(monkeypatch):
    said = []

    async def catalogue(engine, lang):
        return [{"id": f"{lang}-AZ-BabekNeural"}]

    async def speak(engine, voice, text, out):
        said.append((voice, text))
    monkeypatch.setattr(voxa, "voice_catalogue", catalogue)
    monkeypatch.setattr(voxa, "speak_sample", speak)
    assert voxa.service_check("edge", "az")["ok"] is True
    assert said == [("az-AZ-BabekNeural", voxa.SAMPLE_LINES["az"])]

    async def silent(engine, voice, text, out):
        raise RuntimeError("No audio was received")
    monkeypatch.setattr(voxa, "speak_sample", silent)
    result = voxa.service_check("edge", "az")
    assert result["ok"] is False and "No audio" in result["detail"]


# ── in the console ──

@pytest.fixture
def server(tmp_path, monkeypatch):
    import voxa_server as srv
    monkeypatch.setattr(srv, "_service_checks", {})
    monkeypatch.setattr(srv, "WORKSPACE", tmp_path / "ws")
    monkeypatch.setattr(srv, "read_settings", lambda: {})
    return srv


def test_the_studio_asks_only_about_the_services_a_dub_would_use(server, monkeypatch):
    from fastapi.testclient import TestClient
    asked = []

    def check(service, lang):
        asked.append((service, lang))
        return {"ok": service == "edge", "reason": None if service == "edge" else "refused",
                "detail": ""}
    monkeypatch.setattr(voxa, "service_check", check)
    client = TestClient(server.app)
    both = client.get("/api/services", params={"translator": "google", "tts": "edge",
                                                "lang": "az"}).json()["services"]
    assert [(s["id"], s["ok"]) for s in both] == [("google", False), ("edge", True)]
    client.get("/api/services", params={"translator": "google", "tts": "piper", "lang": "az"})
    assert asked == [("google", "az"), ("edge", "az")]          # the second time, remembered
    none = client.get("/api/services", params={"translator": "ollama", "tts": "piper"}).json()
    assert none == {"services": []}
    assert client.get("/api/services", params={"translator": "google", "tts": "edge",
                                                "lang": "a z"}).status_code == 422


def test_an_offline_job_runs_voxa_offline(server, tmp_path, monkeypatch):
    seen = {}

    async def launch(*cmd, **kwargs):
        seen["cmd"] = list(cmd)
        raise OSError("not launched in a test")
    monkeypatch.setattr(server.asyncio, "create_subprocess_exec", launch)
    job = server.Job(id="j", file_name="v.mp4", work_dir=tmp_path, config=server.JobConfigModel(
        targetLang="de", translator="ollama", tts="piper", offline=True))
    asyncio.run(server._run_job(job))
    assert "--offline" in seen["cmd"]


def test_the_studio_learns_whether_an_offline_dub_is_possible(server, monkeypatch):
    monkeypatch.setattr(voxa, "_ollama_models", lambda timeout=2.0: ["qwen3"])
    monkeypatch.setattr(voxa, "_find_piper", lambda: None)
    assert server.options()["offline"] == {"ollama": True, "ollamaModels": ["qwen3"],
                                           "piper": False}
