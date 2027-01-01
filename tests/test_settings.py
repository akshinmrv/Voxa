"""
Unit tests for the operator server's Settings & API-key layer (P0 — Foundation).

These cover the deterministic file/merge/masking logic in isolation: the settings
JSON store, the .env key store, and value masking. Real file paths are redirected to
a tmp dir so nothing touches the developer's own .voxa_serve/ or .env.

Run:  pytest -q tests/test_settings.py
"""
import asyncio

import pytest
from fastapi.testclient import TestClient

import voxa_server as srv


@pytest.fixture
def store(tmp_path, monkeypatch):
    """Point the settings file and .env at a fresh tmp dir for each test."""
    monkeypatch.setattr(srv, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(srv, "ENV_FILE", str(tmp_path / ".env"))
    # Keep the process environment clean of the keys we touch.
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("DEFTROUTER_API_KEY", raising=False)
    return tmp_path


# ── settings JSON store ──────────────────────────────────
def test_defaults_when_no_file(store):
    s = srv.read_settings()
    assert s["version"] == srv.SETTINGS_VERSION
    assert s["defaultTranslator"] == "google"
    assert s["defaultTts"] == "edge"
    assert s["translation"] == {"prompt": None, "fallback": None, "glossary": None}


def test_write_then_read_roundtrip(store):
    srv.write_settings({"defaultTranslator": "openai"})
    assert srv.read_settings()["defaultTranslator"] == "openai"
    # Untouched keys keep their defaults.
    assert srv.read_settings()["defaultTts"] == "edge"


def test_partial_patch_ignores_none(store):
    srv.write_settings({"defaultTranslator": "anthropic"})
    srv.write_settings({"defaultTranslator": None, "defaultTts": "openai"})
    s = srv.read_settings()
    assert s["defaultTranslator"] == "anthropic"  # None patch left it alone
    assert s["defaultTts"] == "openai"


def test_nested_group_merges(store):
    srv.write_settings({"translation": {"prompt": "Custom {target_lang}"}})
    srv.write_settings({"speech": {"instructions": "warm"}})
    s = srv.read_settings()
    assert s["translation"]["prompt"] == "Custom {target_lang}"
    assert s["speech"]["instructions"] == "warm"  # a different group is untouched


def test_missing_keys_backfilled_from_defaults(store):
    # An older/sparse on-disk file must still read back fully shaped.
    (store / "settings.json").write_text('{"defaultTranslator": "openai"}', encoding="utf-8")
    s = srv.read_settings()
    assert s["defaultTts"] == "edge"
    assert s["advanced"] == {"speechRate": None, "qualityGate": False, "ttsWorkers": None,
                             "maxConcurrentJobs": None, "autoDownload": False,
                             "checkUpdates": True, "device": None,
                             "maxUploadGB": None, "minFreeGB": None,
                             "cleanAfterDownloadHours": None}


def test_invalid_file_falls_back_to_defaults(store):
    (store / "settings.json").write_text("not json", encoding="utf-8")
    assert srv.read_settings()["defaultTranslator"] == "google"


def test_reset_removes_file(store):
    srv.write_settings({"defaultTranslator": "openai"})
    srv.reset_settings()
    assert not (store / "settings.json").exists()
    assert srv.read_settings()["defaultTranslator"] == "google"


# ── masking ──────────────────────────────────────────────
def test_mask_shows_only_last_four():
    assert srv._mask("sk-abcdef1234") == "••••1234"


def test_mask_short_value_fully_hidden():
    assert srv._mask("abc") == "••••"
    assert srv._mask("") == "••••"


# ── .env key store ───────────────────────────────────────
def test_set_key_writes_env_and_environ(store):
    srv.set_env_key("OPENAI_API_KEY", "sk-test1234")
    assert "OPENAI_API_KEY=sk-test1234" in (store / ".env").read_text(encoding="utf-8")
    import os
    assert os.environ["OPENAI_API_KEY"] == "sk-test1234"


def test_set_key_upserts_not_duplicates(store):
    srv.set_env_key("OPENAI_API_KEY", "sk-first")
    srv.set_env_key("OPENAI_API_KEY", "sk-second")
    body = (store / ".env").read_text(encoding="utf-8")
    assert body.count("OPENAI_API_KEY=") == 1
    assert "sk-second" in body


def test_set_key_preserves_other_lines(store):
    (store / ".env").write_text("OTHER=keep\nANTHROPIC_API_KEY=sk-ant\n", encoding="utf-8")
    srv.set_env_key("OPENAI_API_KEY", "sk-new")
    body = (store / ".env").read_text(encoding="utf-8")
    assert "OTHER=keep" in body
    assert "ANTHROPIC_API_KEY=sk-ant" in body
    assert "OPENAI_API_KEY=sk-new" in body


def test_delete_key_removes_line_and_environ(store):
    srv.set_env_key("OPENAI_API_KEY", "sk-test")
    srv.delete_env_key("OPENAI_API_KEY")
    import os
    assert "OPENAI_API_KEY" not in os.environ
    assert "OPENAI_API_KEY" not in (store / ".env").read_text(encoding="utf-8")


def test_key_status_reports_masked(store):
    srv.set_env_key("OPENAI_API_KEY", "sk-abcdef9999")
    status = {row["provider"]: row for row in srv.read_key_status()}
    assert status["openai"]["hasKey"] is True
    assert status["openai"]["masked"] == "••••9999"
    assert status["anthropic"]["hasKey"] is False
    assert status["anthropic"]["masked"] is None


def test_key_status_never_returns_raw_value(store):
    srv.set_env_key("OPENAI_API_KEY", "sk-supersecret")
    for row in srv.read_key_status():
        assert "sk-supersecret" not in str(row)


# ── validation helper ────────────────────────────────────
def test_valid_translators_includes_registry_and_builtin():
    v = srv.valid_translators()
    assert {"google", "ollama", "openai", "anthropic"} <= v


# ── P1: per-provider model + connection test ─────────────
def test_default_settings_has_provider_slots():
    p = srv.default_settings()["providers"]
    assert p["openai"] == {"model": None}
    assert p["anthropic"] == {"model": None}


def test_provider_model_args_uses_saved_model():
    settings = {"providers": {"openai": {"model": "gpt-5"}}}
    assert srv.provider_model_args("openai", settings) == ["--openai_model", "gpt-5"]


def test_provider_model_args_empty_without_model():
    assert srv.provider_model_args("openai", {"providers": {"openai": {"model": None}}}) == []
    assert srv.provider_model_args("anthropic", {}) == []


def test_provider_model_args_ignores_non_llm_translator():
    assert srv.provider_model_args("google", {"providers": {"google": {"model": "x"}}}) == []


def test_provider_settings_merge_preserves_siblings(store):
    srv.write_settings({"providers": {"openai": {"model": "gpt-5"}}})
    s = srv.read_settings()
    assert s["providers"]["openai"]["model"] == "gpt-5"
    assert s["providers"]["anthropic"] == {"model": None}  # sibling untouched


def test_test_provider_unknown():
    assert srv.test_provider("gemini")["ok"] is False


def test_test_provider_no_key(store):
    result = srv.test_provider("openai")
    assert result["ok"] is False
    assert "key" in result["error"].lower()


def test_test_provider_sends_the_openrouter_key_to_openrouter(store, monkeypatch):
    # It used to go to api.openai.com, which refused it, so the test always failed. And
    # OpenRouter's model list is public, so the key is tried on its key endpoint instead.
    from types import SimpleNamespace
    seen = {}

    def _factory(api_key=None, base_url=None):
        seen["base_url"] = base_url
        models = SimpleNamespace(list=lambda: seen.setdefault("path", "models"))
        return SimpleNamespace(get=lambda path, cast_to: seen.setdefault("path", path),
                               models=models)

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    monkeypatch.setattr(srv.voxa, "get_openai_client", _factory)
    assert srv.test_provider("openrouter")["ok"] is True
    assert seen == {"base_url": srv.voxa.OPENROUTER_BASE_URL, "path": "/key"}


def test_build_options_exposes_default_model():
    translators = {t["id"]: t for t in srv.build_options()["translators"]}
    assert translators["openai"]["defaultModel"] == voxa_default_model("openai")
    assert "defaultModel" not in translators["google"]  # non-LLM has no model


def voxa_default_model(pid: str) -> str:
    import voxa
    return voxa.LLM_PROVIDERS[pid]["default_model"]


# ── HTTP endpoints (FastAPI) ─────────────────────────────
@pytest.fixture
def client(store):
    """TestClient with the local-only guard bypassed (TestClient's host isn't loopback)."""
    srv.app.dependency_overrides[srv.require_local] = lambda: None
    try:
        yield TestClient(srv.app)
    finally:
        srv.app.dependency_overrides.pop(srv.require_local, None)


def test_guard_blocks_non_local_caller(store):
    # Without the override, the TestClient host ("testclient") is not loopback → 403.
    c = TestClient(srv.app)
    assert c.put("/api/settings", json={"defaultTts": "openai"}).status_code == 403


def test_guard_says_how_to_do_it_from_elsewhere(store):
    # From another machine (a container's bridge too), the way in is the access token.
    detail = TestClient(srv.app).put("/api/settings", json={"defaultTts": "openai"}).json()
    assert "only from the machine Voxa runs on" in detail["detail"]
    assert "access token" in detail["detail"]


def test_get_settings_is_open(store):
    # Reading settings needs no guard (no secrets), so it works even for TestClient.
    assert TestClient(srv.app).get("/api/settings").status_code == 200


def test_put_settings_roundtrip_over_http(client):
    r = client.put("/api/settings", json={"defaultTranslator": "anthropic"})
    assert r.status_code == 200
    assert r.json()["defaultTranslator"] == "anthropic"
    assert client.get("/api/settings").json()["defaultTranslator"] == "anthropic"


def test_put_settings_rejects_unknown_translator(client):
    r = client.put("/api/settings", json={"defaultTranslator": "nope"})
    assert r.status_code == 422


def test_reset_over_http(client):
    client.put("/api/settings", json={"defaultTranslator": "openai"})
    client.post("/api/settings/reset")
    assert client.get("/api/settings").json()["defaultTranslator"] == "google"


def test_put_and_get_key_over_http(client):
    r = client.put("/api/keys/openai", json={"value": "sk-http1234"})
    assert r.status_code == 200
    openai = {row["provider"]: row for row in r.json()["keys"]}["openai"]
    assert openai["hasKey"] is True
    assert openai["masked"] == "••••1234"
    # The raw value is never in the response.
    assert "sk-http1234" not in r.text


def test_put_key_unknown_provider_404(client):
    assert client.put("/api/keys/cohere", json={"value": "x"}).status_code == 404


def test_put_key_empty_value_422(client):
    assert client.put("/api/keys/openai", json={"value": "   "}).status_code == 422


def test_delete_key_over_http(client):
    client.put("/api/keys/openai", json={"value": "sk-todelete"})
    r = client.delete("/api/keys/openai")
    assert r.status_code == 200
    openai = {row["provider"]: row for row in r.json()["keys"]}["openai"]
    assert openai["hasKey"] is False


def test_put_settings_rejects_unknown_provider(client):
    r = client.put("/api/settings", json={"providers": {"gemini": {"model": "x"}}})
    assert r.status_code == 422


def test_provider_test_endpoint_no_key(client):
    r = client.post("/api/providers/openai/test")
    assert r.status_code == 200
    assert r.json()["ok"] is False  # no key configured in the tmp env


# ── P2: translation style guidance ───────────────────────
def test_translation_prompt_args_when_set():
    settings = {"translation": {"prompt": "formal, medical register"}}
    assert srv.translation_prompt_args("openai", settings) == \
        ["--translation-prompt", "formal, medical register"]


def test_translation_prompt_args_empty():
    assert srv.translation_prompt_args("openai", {"translation": {"prompt": None}}) == []
    assert srv.translation_prompt_args("openai", {"translation": {"prompt": "  "}}) == []


def test_translation_prompt_args_ignored_for_non_llm():
    settings = {"translation": {"prompt": "x"}}
    assert srv.translation_prompt_args("google", settings) == []


def test_translation_prompt_roundtrip_over_http(client):
    r = client.put("/api/settings", json={"translation": {"prompt": "warm and concise"}})
    assert r.status_code == 200
    assert client.get("/api/settings").json()["translation"]["prompt"] == "warm and concise"


def test_translation_prompt_too_long_rejected(client):
    r = client.put("/api/settings", json={"translation": {"prompt": "x" * 4001}})
    assert r.status_code == 422


# ── P3: speech style ─────────────────────────────────────
def test_compile_speech_style_presets_and_free_text():
    settings = {"speech": {"presets": ["warm", "documentary"], "instructions": "brand voice"}}
    out = srv.compile_speech_style(settings)
    assert "warm and reassuring" in out
    assert "documentary-narrator" in out
    assert out.endswith("brand voice")


def test_compile_speech_style_ignores_unknown_presets():
    assert srv.compile_speech_style({"speech": {"presets": ["nope"]}}) == ""


def test_compile_speech_style_empty():
    assert srv.compile_speech_style({}) == ""
    assert srv.compile_speech_style({"speech": {"presets": [], "instructions": "  "}}) == ""


def test_speech_style_args_only_for_openai_tts():
    settings = {"speech": {"presets": ["warm"], "instructions": ""}}
    assert srv.speech_style_args("openai", settings) == \
        ["--openai-tts-instructions", "warm and reassuring"]
    assert srv.speech_style_args("edge", settings) == []
    assert srv.speech_style_args("piper", settings) == []


def test_speech_style_args_empty_style_passes_nothing():
    # No style → no flag → voxa falls back to the guard-only default.
    assert srv.speech_style_args("openai", {"speech": {"presets": []}}) == []


def test_speech_settings_roundtrip_over_http(client):
    r = client.put("/api/settings",
                   json={"speech": {"presets": ["warm"], "instructions": "friendly"}})
    assert r.status_code == 200
    speech = client.get("/api/settings").json()["speech"]
    assert speech["presets"] == ["warm"]
    assert speech["instructions"] == "friendly"


def test_speech_unknown_preset_rejected(client):
    r = client.put("/api/settings", json={"speech": {"presets": ["bogus"]}})
    assert r.status_code == 422


def test_speech_instructions_too_long_rejected(client):
    r = client.put("/api/settings", json={"speech": {"instructions": "x" * 2001}})
    assert r.status_code == 422


def test_build_options_exposes_speech_presets():
    presets = {p["id"] for p in srv.build_options()["speechPresets"]}
    assert {"warm", "documentary", "energetic"} <= presets


# ── Content-keyed work dir: reuse transcription across dubs (bug fix) ──
def test_same_content_key_same_work_dir():
    a = srv._video_work_dir("abc123def456ghijklmnop")
    b = srv._video_work_dir("abc123def456ghijklmnop")
    assert a == b  # same video → same dir → engine reuses its cached transcription


def test_different_content_key_different_work_dir():
    assert srv._video_work_dir("aaaa1111bbbb2222") != srv._video_work_dir("cccc3333dddd4444")


def test_work_dir_lives_under_jobs_dir():
    assert srv._video_work_dir("deadbeefdeadbeef").parent == srv.JOBS_DIR


def test_unknown_content_key_still_gives_a_dir():
    # After a restart the hash may be missing; a random dir is fine (no crash, no reuse).
    d = srv._video_work_dir(None)
    assert d.parent == srv.JOBS_DIR and len(d.name) == 16


def test_identical_bytes_hash_to_same_key():
    # The property the fix relies on: re-uploading the same video yields the same key.
    import hashlib
    data = b"fake video bytes" * 1000
    k1 = hashlib.sha256(data).hexdigest()
    k2 = hashlib.sha256(data).hexdigest()
    assert srv._video_work_dir(k1) == srv._video_work_dir(k2)


# ── P4: translation fallback + advanced timing ───────────
def test_error_from_log_line_extracts_reason():
    # The exact line a rejected TTS key produces.
    line = ("2026-07-18 10:17:12,177 - ERROR - openai produced no speech for any of the 2 "
            "segments — the dub would be silent. Check the engine's API key.")
    assert srv.error_from_log_line(line) == (
        "openai produced no speech for any of the 2 segments — the dub would be silent. "
        "Check the engine's API key.")


def test_error_from_log_line_handles_plain_and_non_errors():
    assert srv.error_from_log_line("❌ OpenAI TTS selected but no API key found.") == \
        "❌ OpenAI TTS selected but no API key found."
    assert srv.error_from_log_line("2026-07-18 10:17:12 - INFO - [3/7] Transcribing...") is None
    assert srv.error_from_log_line("") is None


def test_translation_fallback_args():
    assert srv.translation_fallback_args({"translation": {"fallback": "google"}}) == \
        ["--fallback-translator", "google"]
    assert srv.translation_fallback_args({"translation": {"fallback": None}}) == []
    assert srv.translation_fallback_args({}) == []


def test_advanced_timing_args_passes_and_clamps():
    assert srv.advanced_timing_args({"advanced": {"speechRate": 16.0}}) == \
        ["--speech-rate", "16.0"]
    assert srv.advanced_timing_args({"advanced": {"speechRate": None}}) == []
    # Defensive clamp even if a bad value slipped past validation.
    assert srv.advanced_timing_args({"advanced": {"speechRate": 999}}) == \
        ["--speech-rate", str(srv.SPEECH_RATE_MAX)]


def test_advanced_timing_args_quality_gate():
    assert srv.advanced_timing_args({"advanced": {"qualityGate": True}}) == ["--quality-gate"]
    assert "--quality-gate" not in srv.advanced_timing_args({"advanced": {"qualityGate": False}})
    both = srv.advanced_timing_args({"advanced": {"speechRate": 15, "qualityGate": True}})
    assert both == ["--speech-rate", "15.0", "--quality-gate"]


def test_advanced_timing_args_tts_workers():
    assert srv.advanced_timing_args({"advanced": {"ttsWorkers": 8}}) == ["--tts-workers", "8"]
    assert srv.advanced_timing_args({"advanced": {"ttsWorkers": None}}) == []
    # Defensive clamp even if a bad value slipped past validation.
    assert srv.advanced_timing_args({"advanced": {"ttsWorkers": 999}}) == \
        ["--tts-workers", str(srv.TTS_WORKERS_MAX)]
    assert srv.advanced_timing_args({"advanced": {"ttsWorkers": 0}}) == \
        ["--tts-workers", str(srv.TTS_WORKERS_MIN)]


def test_fallback_roundtrip_and_validation(client):
    assert client.put("/api/settings",
                      json={"translation": {"fallback": "google"}}).status_code == 200
    assert client.get("/api/settings").json()["translation"]["fallback"] == "google"
    assert client.put("/api/settings",
                      json={"translation": {"fallback": "nope"}}).status_code == 422


def test_speech_rate_roundtrip_and_validation(client):
    assert client.put("/api/settings", json={"advanced": {"speechRate": 17}}).status_code == 200
    assert client.get("/api/settings").json()["advanced"]["speechRate"] == 17
    assert client.put("/api/settings", json={"advanced": {"speechRate": 100}}).status_code == 422
    assert client.put("/api/settings",
                      json={"advanced": {"speechRate": "fast"}}).status_code == 422


def test_tts_workers_roundtrip_and_validation(client):
    assert client.put("/api/settings", json={"advanced": {"ttsWorkers": 8}}).status_code == 200
    assert client.get("/api/settings").json()["advanced"]["ttsWorkers"] == 8
    assert client.put("/api/settings", json={"advanced": {"ttsWorkers": 99}}).status_code == 422
    assert client.put("/api/settings", json={"advanced": {"ttsWorkers": 0}}).status_code == 422
    assert client.put("/api/settings",
                      json={"advanced": {"ttsWorkers": "many"}}).status_code == 422


# ── Operator console diarization ─────────────────────────
def test_diarize_args_builds_flags():
    base = dict(targetLang="tr", translator="google", tts="edge")
    assert srv.diarize_args(srv.JobConfigModel(**base)) == []
    assert srv.diarize_args(srv.JobConfigModel(**base, diarize=True)) == ["--diarize"]
    assert srv.diarize_args(srv.JobConfigModel(**base, diarize=True, numSpeakers=2)) == \
        ["--diarize", "--num-speakers", "2"]
    assert srv.diarize_args(srv.JobConfigModel(**base, diarize=True, maxSpeakers=3)) == \
        ["--diarize", "--max-speakers", "3"]
    # An exact count wins over an upper bound.
    assert srv.diarize_args(
        srv.JobConfigModel(**base, diarize=True, numSpeakers=2, maxSpeakers=5)) == \
        ["--diarize", "--num-speakers", "2"]


def test_build_options_reports_diarize_availability():
    # The job form uses this flag to offer diarization only when the extra is installed.
    assert "diarizeAvailable" in srv.build_options()


# ── Concurrent dubbing jobs ──────────────────────────────
def test_max_concurrent_jobs_defaults_and_clamps(monkeypatch):
    monkeypatch.setattr(srv, "auto_concurrent_jobs", lambda: 3)
    assert srv.max_concurrent_jobs({}) == 3                 # what the machine can take
    assert srv.max_concurrent_jobs({"advanced": {"maxConcurrentJobs": 2}}) == 2
    # Out-of-range and junk values fall back to something safe rather than raising.
    assert srv.max_concurrent_jobs({"advanced": {"maxConcurrentJobs": 99}}) == \
        srv.CONCURRENT_JOBS_MAX
    assert srv.max_concurrent_jobs({"advanced": {"maxConcurrentJobs": 0}}) == \
        srv.CONCURRENT_JOBS_MIN
    assert srv.max_concurrent_jobs({"advanced": {"maxConcurrentJobs": "x"}}) == 3


@pytest.mark.parametrize("cpus, gpu_gb, dubs", [
    (12, None, 1),          # no NVIDIA GPU: Whisper and the voices are on the CPU
    (12, 8.0, 1),           # a laptop GPU: one 6 GB dub
    (31, 80.0, 3),          # the A100 pod: 31 CPUs of quota
    (256, 80.0, 4),         # the ceiling
    (4, 24.0, 1),           # few CPUs
])
def test_the_automatic_limit_follows_the_cpus_and_the_gpu(cpus, gpu_gb, dubs):
    assert srv.concurrency_for(cpus, gpu_gb) == dubs


def test_a_server_may_raise_the_ceiling(monkeypatch):
    monkeypatch.setenv("VOXA_MAX_CONCURRENT_JOBS", "8")
    assert srv._concurrent_jobs_ceiling() == 8
    monkeypatch.setenv("VOXA_MAX_CONCURRENT_JOBS", "99")
    assert srv._concurrent_jobs_ceiling() == 16
    monkeypatch.setenv("VOXA_MAX_CONCURRENT_JOBS", "lots")
    assert srv._concurrent_jobs_ceiling() == 4


def test_the_console_is_told_the_automatic_limit(monkeypatch):
    monkeypatch.setattr(srv, "auto_concurrent_jobs", lambda: 3)
    assert srv.build_options()["concurrency"] == {"auto": 3, "max": srv.CONCURRENT_JOBS_MAX}


def _peak_in_flight(work_dirs, limit, monkeypatch):
    """Run one gated task per work dir at the same time; return how many ever overlapped."""
    monkeypatch.setattr(srv, "max_concurrent_jobs", lambda settings=None: limit)
    # Fresh primitives: each asyncio.run() below is a new event loop.
    monkeypatch.setattr(srv, "_WORKDIR_LOCKS", {})
    monkeypatch.setattr(srv, "_JOB_SLOTS", None)
    monkeypatch.setattr(srv, "_running_jobs", 0)
    cfg = srv.JobConfigModel(targetLang="tr", translator="google", tts="edge")
    jobs = [srv.Job(id=str(i), file_name="v.mp4", config=cfg, work_dir=d)
            for i, d in enumerate(work_dirs)]
    state = {"now": 0, "peak": 0}

    async def run(job):
        async with srv._job_gate(job):
            state["now"] += 1
            state["peak"] = max(state["peak"], state["now"])
            await asyncio.sleep(0.02)
            state["now"] -= 1

    async def main():
        await asyncio.wait_for(asyncio.gather(*(run(j) for j in jobs)), timeout=10)

    asyncio.run(main())
    return state["peak"]


def test_jobs_on_different_videos_run_concurrently(tmp_path, monkeypatch):
    dirs = [tmp_path / "a", tmp_path / "b", tmp_path / "c"]
    assert _peak_in_flight(dirs, limit=2, monkeypatch=monkeypatch) == 2


def test_default_limit_keeps_jobs_serialised(tmp_path, monkeypatch):
    dirs = [tmp_path / "a", tmp_path / "b"]
    assert _peak_in_flight(dirs, limit=1, monkeypatch=monkeypatch) == 1


def test_jobs_sharing_a_work_dir_never_overlap(tmp_path, monkeypatch):
    # Same source dubbed twice (e.g. to two languages): the content-keyed work dir and its
    # resume state are shared, so these must serialise even with slots to spare.
    same = tmp_path / "same"
    assert _peak_in_flight([same, same, same], limit=3, monkeypatch=monkeypatch) == 1


def test_put_settings_rejects_out_of_range_concurrency(client):
    too_many = srv.CONCURRENT_JOBS_MAX + 1
    r = client.put("/api/settings", json={"advanced": {"maxConcurrentJobs": too_many}})
    assert r.status_code == 422
    assert client.put("/api/settings",
                      json={"advanced": {"maxConcurrentJobs": "two"}}).status_code == 422


def test_put_settings_accepts_concurrency(client):
    r = client.put("/api/settings", json={"advanced": {"maxConcurrentJobs": 2}})
    assert r.status_code == 200
    assert r.json()["advanced"]["maxConcurrentJobs"] == 2


def test_auto_download_defaults_off_and_roundtrips(client):
    # Saving a dub automatically is opt-in; the console reads this flag to decide.
    assert client.get("/api/settings").json()["advanced"]["autoDownload"] is False
    r = client.put("/api/settings", json={"advanced": {"autoDownload": True}})
    assert r.status_code == 200
    assert r.json()["advanced"]["autoDownload"] is True
    assert client.get("/api/settings").json()["advanced"]["autoDownload"] is True


# ── Operator console URL source ──────────────────────────
_URL_CFG = {"targetLang": "tr", "translator": "google", "tts": "edge"}


def test_build_options_reports_url_availability():
    # A file's own link works without yt-dlp; the form says which links need it.
    options = srv.build_options()
    assert options["urlAvailable"] is True and "ytdlpAvailable" in options


def test_create_job_rejects_missing_source(client):
    # Neither an uploaded file nor a URL was given.
    r = client.post("/api/jobs", json={"config": _URL_CFG})
    assert r.status_code == 400


def test_create_job_rejects_non_url_source(client):
    r = client.post("/api/jobs", json={"sourceUrl": "not a url", "config": _URL_CFG})
    assert r.status_code == 400


def test_create_job_url_requires_ytdlp(client, monkeypatch):
    import voxa
    monkeypatch.setattr(voxa, "_ytdlp_available", lambda: False)
    r = client.post("/api/jobs",
                    json={"sourceUrl": "https://example.com/watch?v=1", "config": _URL_CFG})
    assert r.status_code == 400
    assert "yt-dlp" in r.json()["detail"]


def test_a_files_own_link_needs_no_ytdlp(client, monkeypatch, tmp_path):
    import voxa

    async def _noop(job):
        return None

    monkeypatch.setattr(voxa, "_ytdlp_available", lambda: False)
    monkeypatch.setattr(srv, "_run_job", _noop)
    monkeypatch.setattr(srv, "JOBS_DIR", tmp_path / "jobs")
    for url in ("https://example.com/v.mp4", "s3://bucket/talks/v.mp4",
                "https://drive.google.com/file/d/1AbCdEfGhIjKlMn/view?usp=sharing"):
        r = client.post("/api/jobs", json={"sourceUrl": url, "config": _URL_CFG})
        assert r.status_code == 200, (url, r.text)


def test_create_job_by_url_creates_job(client, monkeypatch, tmp_path):
    import voxa

    async def _noop(job):  # don't actually download or spawn the voxa subprocess
        return None

    monkeypatch.setattr(voxa, "_ytdlp_available", lambda: True)
    monkeypatch.setattr(srv, "_run_job", _noop)
    monkeypatch.setattr(srv, "JOBS_DIR", tmp_path / "jobs")
    url = "https://example.com/v.mp4"
    r = client.post("/api/jobs", json={"sourceUrl": url, "config": _URL_CFG})
    assert r.status_code == 200
    job = srv.JOBS[r.json()["jobId"]]
    assert job.source_url == url
    assert job.file_name == url


def test_options_find_the_extras_without_importing_them(monkeypatch):
    """Importing pyannote to see whether it's there took 10 s, and the Studio waited for it the
    first time it opened; the form only needs to know it is installed."""
    import voxa
    monkeypatch.setattr(voxa, "_pyannote_available", lambda: pytest.fail("imported pyannote"))
    monkeypatch.setattr(voxa, "_ytdlp_available", lambda: pytest.fail("imported yt-dlp"))
    looked = []
    monkeypatch.setattr(voxa, "_has_module", lambda name: looked.append(name) or name == "yt_dlp")
    options = srv.build_options()
    assert options["diarizeAvailable"] is False and options["ytdlpAvailable"] is True
    assert {"pyannote.audio", "yt_dlp"} <= set(looked)


def test_deftrouter_is_optional_and_has_an_independent_model(store):
    settings = {"providers": {"deftrouter": {"model": "alternate"}}}
    entry = next(t for t in srv.build_options()["translators"] if t["id"] == "deftrouter")
    assert entry["label"] == "Deftrouter"
    assert entry["defaultModel"] == "openai-gpt-5-4-mini"
    assert srv.provider_model_args("deftrouter", settings) == ["--deftrouter_model", "alternate"]
    assert srv.provider_model_args("openai", settings) == []


def test_deftrouter_key_check_does_not_echo_the_error_body(store, monkeypatch):
    from types import SimpleNamespace

    def fail():
        raise RuntimeError("private response")

    def factory(key, url):
        assert (key, url) == ("example", "https://api.deftrouter.com/v1")
        return SimpleNamespace(models=SimpleNamespace(list=fail))

    monkeypatch.setenv("DEFTROUTER_API_KEY", "example")
    monkeypatch.setattr(srv.voxa, "get_openai_client", factory)
    result = srv.test_provider("deftrouter")
    assert result == {"ok": False, "error": "Could not verify the Deftrouter key or connection."}
