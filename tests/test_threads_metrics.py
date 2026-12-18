"""Threads and metrics (audit WP-06): each dub takes its share of the cores and leaves a
thread count the user set alone, and every run, a failed one too, writes metrics.json."""
import asyncio
import json
import logging
from types import SimpleNamespace

import pytest

import voxa

# ── the thread budget ──

@pytest.mark.parametrize("cpus, jobs, asked, threads", [
    (12, 1, None, 12), (12, 4, None, 3), (2, 4, None, 1), (None, 1, None, 1),
    (12, 4, 6, 6), (8, 0, None, 8)])
def test_a_dub_takes_its_share_of_the_cores(cpus, jobs, asked, threads):
    assert voxa.thread_budget(cpus, jobs, asked) == threads


class _Torch:
    def __init__(self):
        self.threads = None

    def set_num_threads(self, n):
        self.threads = n


@pytest.fixture
def torch(monkeypatch):
    fake = _Torch()
    monkeypatch.setattr(voxa, "torch", fake)
    monkeypatch.setattr(voxa.os, "cpu_count", lambda: 12)
    return fake


def test_the_budget_goes_to_torch_and_to_the_engines_it_starts(torch):
    env = {"VOXA_PARALLEL_JOBS": "3"}
    assert voxa.apply_thread_budget(environ=env) == (4, "12 cores / 3 dubs at once")
    assert torch.threads == 4
    assert env["OMP_NUM_THREADS"] == env["MKL_NUM_THREADS"] == "4"


def test_a_thread_count_the_user_set_is_kept(torch):
    env = {"OMP_NUM_THREADS": "2", "VOXA_PARALLEL_JOBS": "1"}
    assert voxa.apply_thread_budget(environ=env) == (2, "OMP_NUM_THREADS")
    assert env == {"OMP_NUM_THREADS": "2", "VOXA_PARALLEL_JOBS": "1"} and torch.threads == 2


def test_threads_asked_for_are_used_without_overwriting_what_was_set(torch):
    env = {"MKL_NUM_THREADS": "7"}
    assert voxa.apply_thread_budget(5, environ=env) == (5, "--threads")
    assert env == {"MKL_NUM_THREADS": "7", "OMP_NUM_THREADS": "5"} and torch.threads == 5


def test_the_console_tells_each_dub_how_many_run_at_once(tmp_path, monkeypatch):
    import voxa_server as srv
    monkeypatch.setattr(srv, "read_settings", lambda: {"advanced": {"maxConcurrentJobs": 3}})
    monkeypatch.setattr(srv, "WORKSPACE", tmp_path / "ws")
    seen = {}

    async def launch(*cmd, **kwargs):
        seen.update(kwargs["env"])
        raise OSError("not launched in a test")
    monkeypatch.setattr(srv.asyncio, "create_subprocess_exec", launch)
    job = srv.Job(id="j", file_name="v.mp4", work_dir=tmp_path, config=srv.JobConfigModel(
        targetLang="az", translator="google", tts="edge"))
    asyncio.run(srv._run_job(job))
    assert seen["VOXA_PARALLEL_JOBS"] == "3"


# ── metrics ──

class _Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def test_each_step_is_timed_and_one_taken_from_an_earlier_run_is_marked(tmp_path):
    clock = _Clock()
    m = voxa.RunMetrics(clock)
    m.work_dir, m.media_seconds = tmp_path, 20.0
    m.on_line("[1/7] ✓ Audio extraction already completed")
    clock.now += 0.5
    m.on_line("[3/7] (0:00:01) Transcribing with Whisper (turbo, backend: openai)...")
    clock.now += 12
    m.on_line("🌍 Detected language: az")               # not a step
    clock.now += 3
    m.on_line("[7/7] (0:00:16) Assembling final video...")
    clock.now += 4.5
    args = SimpleNamespace(threads_used=4, device="cpu", whisper_model="turbo",
                           translator="google", tts="gemini", target_lang="az")
    path = m.write(0, args)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["stages"] == {"extract_audio": {"seconds": 0.5, "skipped": True},
                              "transcription": {"seconds": 15.0},
                              "assembly": {"seconds": 4.5}}
    assert data["total_seconds"] == 20.0 and data["rtf"] == 1.0
    assert data["status"] == "done" and data["threads"] == 4 and data["tts"] == "gemini"
    assert data["voxa"] == voxa.__version__


def test_a_run_with_no_workspace_yet_writes_nothing():
    assert voxa.RunMetrics().write(1) is None


def test_peak_memory_can_be_read_here():
    assert voxa.peak_memory_mb() > 1


def test_the_logger_passes_step_lines_to_the_run(tmp_path):
    logger = voxa.Logger(tmp_path)
    try:
        logger.metrics = voxa.RunMetrics()
        logger.info("[2/7] Enhancing audio (noise reduction)...")
        assert logger.metrics._open[0] == "clean_audio"
    finally:
        for h in list(voxa._LOG.handlers):
            voxa._LOG.removeHandler(h)
            h.close()


def test_a_failed_run_writes_its_metrics_too(tmp_path, monkeypatch):
    async def failing(video_path, args, logger, metrics):
        metrics.work_dir = tmp_path
        metrics.on_line("[3/7] Transcribing…")
        raise RuntimeError("Whisper ran out of memory")
    monkeypatch.setattr(voxa, "_process_video", failing)
    logger = logging.getLogger("test_metrics")
    with pytest.raises(RuntimeError):
        asyncio.run(voxa.process_video("v.mp4", SimpleNamespace(), logger))
    data = json.loads((tmp_path / "metrics.json").read_text(encoding="utf-8"))
    assert data["status"] == "failed" and "transcription" in data["stages"]
    assert getattr(logger, "metrics", None) is None        # the run's metrics are let go
