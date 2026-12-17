"""The defaults a dub starts from (audit WP-02): the Whisper model it transcribes with, in the
CLI and the console alike, the model the quality gate listens with, and the target language."""
import asyncio

import pytest

import voxa

# ── the quality gate's model ──

@pytest.mark.parametrize("lang, choice, model", [
    ("en", "auto", "base"), ("tr", "auto", "base"), ("zh-CN", "auto", "base"),
    ("az", "auto", "small"), ("kk", "auto", "small"), ("ka", None, "small"),
    ("az", "tiny", "tiny"), ("en", "large-v3", "large-v3"), (None, "auto", "small")])
def test_the_gate_listens_with_base_where_whisper_hears_well_and_small_elsewhere(
        lang, choice, model):
    assert voxa.gate_model_for(lang, choice) == model


def _dry_run(tmp_path, monkeypatch, capsys, *argv):
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"x" * 10)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(voxa, "_check_runtime_deps", lambda: True)
    monkeypatch.setattr(voxa, "_check_external_tools", lambda: True)
    monkeypatch.setattr(voxa.sys, "argv", ["voxa", str(video), "--dry-run",
                                           "--env-file", str(tmp_path / "none.env"), *argv])
    asyncio.run(voxa.main())
    return capsys.readouterr()


def test_a_dry_run_names_the_gate_model_it_chose(tmp_path, monkeypatch, capsys):
    out = _dry_run(tmp_path, monkeypatch, capsys, "--target_lang", "az", "--quality-gate").out
    assert "scored with small" in out
    out = _dry_run(tmp_path, monkeypatch, capsys, "--target_lang", "fr", "--quality-gate").out
    assert "scored with base" in out
    out = _dry_run(tmp_path, monkeypatch, capsys, "--target_lang", "az", "--quality-gate",
                   "--gate-model", "medium").out
    assert "scored with medium" in out


# ── the target language ──

def test_a_run_without_a_target_language_says_it_dubs_into_russian(tmp_path, monkeypatch,
                                                                    capsys):
    seen = _dry_run(tmp_path, monkeypatch, capsys)
    assert "No --target_lang given" in seen.err
    assert "→ ru" in seen.out
    named = _dry_run(tmp_path, monkeypatch, capsys, "--target_lang", "az")
    assert "No --target_lang" not in named.err


# ── the Whisper model ──

def test_the_cli_transcribes_with_the_default_whisper_model(tmp_path, monkeypatch, capsys):
    out = _dry_run(tmp_path, monkeypatch, capsys, "--target_lang", "az").out
    assert f"whisper {voxa.DEFAULT_WHISPER_MODEL} " in out


def test_the_console_starts_from_the_same_whisper_model(tmp_path, monkeypatch):
    import voxa_server as srv
    monkeypatch.setattr(srv, "SETTINGS_FILE", tmp_path / "settings.json")
    assert srv.options()["defaultWhisperModel"] == voxa.DEFAULT_WHISPER_MODEL
    assert srv.default_settings()["defaultWhisperModel"] == voxa.DEFAULT_WHISPER_MODEL
    job = srv.JobConfigModel(targetLang="az", translator="google", tts="edge")
    assert job.whisperModel == voxa.DEFAULT_WHISPER_MODEL


def test_a_job_names_a_whisper_model_whisper_has(tmp_path):
    from pydantic import ValidationError

    import voxa_server as srv
    with pytest.raises(ValidationError):
        srv.JobConfigModel(targetLang="az", translator="google", tts="edge",
                           whisperModel="--subtitles")
    assert srv.JobConfigModel(targetLang="az", translator="google", tts="edge",
                              whisperModel="base").whisperModel == "base"


def test_settings_keep_a_default_whisper_model(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import voxa_server as srv
    monkeypatch.setattr(srv, "SETTINGS_FILE", tmp_path / "settings.json")
    srv.app.dependency_overrides[srv.require_local] = lambda: None
    try:
        client = TestClient(srv.app)
        assert client.get("/api/settings").json()["defaultWhisperModel"] == "turbo"
        saved = client.put("/api/settings", json={"defaultWhisperModel": "base"}).json()
        assert saved["defaultWhisperModel"] == "base"
        assert client.put("/api/settings",
                          json={"defaultWhisperModel": "huge"}).status_code == 422
    finally:
        srv.app.dependency_overrides.pop(srv.require_local, None)


def test_older_settings_files_get_the_default_whisper_model(tmp_path, monkeypatch):
    import json

    import voxa_server as srv
    monkeypatch.setattr(srv, "SETTINGS_FILE", tmp_path / "settings.json")
    (tmp_path / "settings.json").write_text(json.dumps({"version": 1, "defaultTts": "edge"}),
                                            encoding="utf-8")
    assert srv.read_settings()["defaultWhisperModel"] == voxa.DEFAULT_WHISPER_MODEL
