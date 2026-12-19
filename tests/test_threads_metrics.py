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
    monkeypatch.setattr(voxa, "cpu_limits", lambda: {"visible": 12, "affinity": 12,
                                                     "quota": None, "effective": 12})
    return fake


def test_the_budget_goes_to_torch_and_to_the_engines_it_starts(torch):
    env = {"VOXA_PARALLEL_JOBS": "3"}
    assert voxa.apply_thread_budget(environ=env) == (4, "12 cores / 3 dubs at once")
    assert torch.threads == 4
    assert {env[name] for name in voxa.THREAD_ENV} == {"4"}
    assert set(voxa.THREAD_ENV) >= {"OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                                    "NUMEXPR_NUM_THREADS", "TORCHINDUCTOR_COMPILE_THREADS"}


def test_a_thread_count_the_user_set_is_kept(torch):
    env = {"OMP_NUM_THREADS": "2", "VOXA_PARALLEL_JOBS": "1"}
    assert voxa.apply_thread_budget(environ=env) == (2, "OMP_NUM_THREADS")
    assert env == {"OMP_NUM_THREADS": "2", "VOXA_PARALLEL_JOBS": "1"} and torch.threads == 2


def test_threads_asked_for_are_used_without_overwriting_what_was_set(torch):
    env = {"MKL_NUM_THREADS": "7", "TORCHINDUCTOR_COMPILE_THREADS": "1"}
    assert voxa.apply_thread_budget(5, environ=env) == (5, "--threads")
    assert env == {"MKL_NUM_THREADS": "7", "TORCHINDUCTOR_COMPILE_THREADS": "1",
                   "OMP_NUM_THREADS": "5", "OPENBLAS_NUM_THREADS": "5",
                   "NUMEXPR_NUM_THREADS": "5"} and torch.threads == 5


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


# ── the CPUs a run can use (audit F-01) ──

@pytest.mark.parametrize("text, cpus", [
    ("max 100000\n", None), ("310000 100000\n", 3.1), ("150000 100000", 1.5),
    ("0 100000", None), ("garbage", None), ("", None)])
def test_cgroup_v2_cpu_max(text, cpus):
    assert voxa.parse_cpu_max(text) == cpus


@pytest.mark.parametrize("quota, period, cpus", [
    ("3112500\n", "100000\n", 31.125), ("-1", "100000", None), ("50000", "100000", 0.5),
    ("x", "100000", None), ("100000", "0", None)])
def test_cgroup_v1_cfs_quota(quota, period, cpus):
    assert voxa.parse_cfs_quota(quota, period) == cpus


@pytest.mark.parametrize("visible, affinity, quota, cpus", [
    (256, 256, 31.1, 31),          # the audit's pod: the quota, not the host's cores
    (128, 128, 13.6, 13),
    (12, 12, None, 12),            # a laptop: nothing limits it
    (12, None, None, 12),          # Windows and macOS have no affinity call
    (64, 8, None, 8),              # taskset / --cpuset-cpus
    (64, 8, 20.0, 8),
    (8, 8, 0.5, 1),                # half a CPU still runs one thread
    (None, None, None, 1)])
def test_the_fewest_cpus_win(visible, affinity, quota, cpus):
    assert voxa.combine_cpu_limits(visible, affinity, quota) == cpus


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_a_container_reads_its_quota_at_the_cgroup_root(tmp_path):
    # /proc/self/cgroup names the host's path, the container sees its own cgroup as the root.
    _write(tmp_path / "proc", "0::/system.slice/docker-abc.scope\n")
    _write(tmp_path / "cg" / "cpu.max", "1360000 100000\n")
    assert voxa.cgroup_cpu_quota(tmp_path / "cg", tmp_path / "proc") == 13.6


def test_a_limit_on_a_parent_cgroup_counts(tmp_path):
    _write(tmp_path / "proc", "0::/user.slice/app.scope\n")
    _write(tmp_path / "cg" / "user.slice" / "app.scope" / "cpu.max", "max 100000\n")
    _write(tmp_path / "cg" / "user.slice" / "cpu.max", "400000 100000\n")
    _write(tmp_path / "cg" / "cpu.max", "800000 100000\n")
    assert voxa.cgroup_cpu_quota(tmp_path / "cg", tmp_path / "proc") == 4.0


def test_cgroup_v1_quota(tmp_path):
    _write(tmp_path / "proc", "12:cpu,cpuacct:/docker/abc\n11:memory:/docker/abc\n")
    _write(tmp_path / "cg" / "cpu,cpuacct" / "cpu.cfs_quota_us", "3112500\n")
    _write(tmp_path / "cg" / "cpu,cpuacct" / "cpu.cfs_period_us", "100000\n")
    assert voxa.cgroup_cpu_quota(tmp_path / "cg", tmp_path / "proc") == 31.125


def test_no_cgroups_means_no_quota(tmp_path):
    assert voxa.cgroup_cpu_quota(tmp_path / "none", tmp_path / "no-proc") is None
    _write(tmp_path / "proc", "0::/\n")
    _write(tmp_path / "cg" / "cpu.max", "max 100000\n")
    assert voxa.cgroup_cpu_quota(tmp_path / "cg", tmp_path / "proc") is None


def test_effective_cpus_on_this_machine_is_at_least_one_and_at_most_what_it_sees():
    limits = voxa.cpu_limits()
    assert 1 <= voxa.effective_cpus() <= (limits["visible"] or 1)


def test_a_quota_sets_the_budget_and_says_so(monkeypatch):
    monkeypatch.setattr(voxa, "torch", None)
    monkeypatch.setattr(voxa, "cpu_limits", lambda: {"visible": 256, "affinity": 256,
                                                     "quota": 31.1, "effective": 31})
    env = {"VOXA_PARALLEL_JOBS": "3"}
    assert voxa.apply_thread_budget(environ=env) == (
        10, "31 of 256 cores (CPU quota) / 3 dubs at once")
    assert env["TORCHINDUCTOR_COMPILE_THREADS"] == "10"


@pytest.mark.parametrize("limits, text", [
    ({"visible": 12, "affinity": 12, "quota": None, "effective": 12}, "12 cores"),
    ({"visible": 256, "affinity": 256, "quota": 31.1, "effective": 31},
     "31 of 256 cores (CPU quota)"),
    ({"visible": 64, "affinity": 8, "quota": None, "effective": 8},
     "8 of 64 cores (CPU affinity)")])
def test_describe_cpus(limits, text):
    assert voxa.describe_cpus(limits) == text


def test_doctor_reports_the_quota_the_cores_and_the_budget():
    limits = {"visible": 256, "affinity": 256, "quota": 31.1, "effective": 31}
    assert voxa.doctor_threads(limits) == (
        "31 for one dub, 10 each with 3 at once; CPU quota 31.1 of 256 visible cores "
        "(--threads sets it)")
    assert voxa.doctor_threads(limits, "4").startswith("4 (OMP_NUM_THREADS, kept); CPU quota")
    laptop = {"visible": 12, "affinity": None, "quota": None, "effective": 12}
    assert voxa.doctor_threads(laptop) == ("12 for one dub, 4 each with 3 at once; 12 cores "
                                           "(--threads sets it)")


@pytest.mark.parametrize("worker", ["voxcpm", "chatterbox", "demucs", "gigaam"])
@pytest.mark.parametrize("value, threads", [("10", 10), ("", None), ("x", None), ("0", None)])
def test_each_engine_worker_keeps_to_its_budget(worker, value, threads, monkeypatch):
    import importlib.util
    path = voxa.Path(voxa.__file__).parent / "voxa_engines" / "workers" / f"{worker}_worker.py"
    spec = importlib.util.spec_from_file_location(f"_w_{worker}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("OMP_NUM_THREADS", value)
    fake = _Torch()
    module._use_thread_budget(fake)
    assert fake.threads == threads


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
