"""The engine pool `voxa serve` keeps (audit F-03): one group of workers per engine and load
options, reached by dubs over a socket with a token, one request per worker at a time, a
dead worker started again, an unused group closed. The workers here are fakes."""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

import voxa
import voxa_engines
from voxa_engines.pool import EnginePool, PoolWorker


class FakeWorker:
    starts, closes = [], []
    lock = threading.Lock()
    active = peak = 0

    def __init__(self, engine_id, log_path=None, env=None):
        self.engine_id, self.env, self.dead = engine_id, env, True

    def start(self, **options):
        FakeWorker.starts.append((self.engine_id, options))
        self.dead = False
        return {"ok": True, "sample_rate": 48000, "device": options.get("device", "cuda")}

    def alive(self):
        return not self.dead

    def request(self, **payload):
        with FakeWorker.lock:
            FakeWorker.active += 1
            FakeWorker.peak = max(FakeWorker.peak, FakeWorker.active)
        try:
            time.sleep(0.05)
            if payload.get("die"):
                self.dead = True
                raise voxa_engines.EngineError("The VoxCPM2 worker exited")
            return {"ok": True, "said": payload.get("text")}
        finally:
            with FakeWorker.lock:
                FakeWorker.active -= 1

    def close(self):
        FakeWorker.closes.append(self.engine_id)
        self.dead = True


@pytest.fixture
def pool(tmp_path):
    FakeWorker.starts, FakeWorker.closes = [], []
    FakeWorker.active = FakeWorker.peak = 0
    made = EnginePool(tmp_path / "engines", env={"OMP_NUM_THREADS": "10"}, idle=3600,
                      dubs_at_once=lambda: 2, make_worker=FakeWorker)
    endpoint = made.start()
    yield made, endpoint
    made.close()


def test_dubs_share_one_loaded_worker(pool):
    made, endpoint = pool
    first, second = PoolWorker("voxcpm", endpoint), PoolWorker("voxcpm", endpoint)
    info = first.start(device="cuda")
    assert info["sample_rate"] == 48000 and info["shared"] is True
    second.start(device="cuda")
    assert first.request(cmd="speak", text="bir")["said"] == "bir"
    assert second.request(cmd="speak", text="iki")["said"] == "iki"
    first.close()
    second.close()
    assert FakeWorker.starts == [("voxcpm", {"device": "cuda"})]     # loaded once
    assert FakeWorker.closes == []                                   # and still loaded
    # another device is another group
    PoolWorker("voxcpm", endpoint).start(device="cpu")
    assert len(FakeWorker.starts) == 2


@pytest.mark.parametrize("dubs, voxcpm, chatterbox", [(1, 1, 1), (2, 1, 2), (3, 1, 3),
                                                       (4, 1, 3)])
def test_voxcpm_has_one_worker_and_chatterbox_one_per_dub_at_once(tmp_path, dubs, voxcpm,
                                                                   chatterbox):
    made = EnginePool(tmp_path, dubs_at_once=lambda: dubs, make_worker=FakeWorker)
    assert (made.workers_for("voxcpm"), made.workers_for("chatterbox")) == (voxcpm, chatterbox)


def test_a_wrong_token_is_refused(pool):
    made, endpoint = pool
    port = endpoint.split(":")[0]
    with pytest.raises(voxa_engines.EngineError, match="refused"):
        PoolWorker("voxcpm", f"{port}:not-the-token").start()
    assert FakeWorker.starts == []


@pytest.mark.parametrize("engine, size", [("voxcpm", 1), ("chatterbox", 2)])
def test_each_worker_answers_one_request_at_a_time(pool, engine, size):
    made, endpoint = pool
    dubs = [PoolWorker(engine, endpoint) for _ in range(4)]
    for dub in dubs:
        dub.start()
    with ThreadPoolExecutor(4) as run:
        said = list(run.map(lambda d: d.request(cmd="speak", text="x")["said"], dubs * 3))
    assert said == ["x"] * 12
    assert FakeWorker.peak == size
    assert len(FakeWorker.starts) == size          # the second Chatterbox worker on demand


def test_a_worker_that_dies_fails_its_request_and_is_started_again(pool):
    made, endpoint = pool
    dub = PoolWorker("voxcpm", endpoint)
    dub.start()
    with pytest.raises(voxa_engines.EngineError, match="exited"):
        dub.request(cmd="speak", text="x", die=True)
    assert dub.request(cmd="speak", text="y")["said"] == "y"
    assert len(FakeWorker.starts) == 2


def test_a_group_no_dub_uses_is_closed_and_loads_again_when_asked(pool):
    made, endpoint = pool
    dub = PoolWorker("voxcpm", endpoint)
    dub.start()
    dub.request(cmd="speak", text="x")
    made.idle = 0
    assert made.close_idle() == ["voxcpm"] and FakeWorker.closes == ["voxcpm"]
    assert made.status() == []
    PoolWorker("voxcpm", endpoint).start()
    assert len(FakeWorker.starts) == 2


def test_the_pools_workers_get_its_thread_budget(pool, tmp_path):
    made, endpoint = pool
    group = made.group("voxcpm", {})
    worker = group._make(0)
    assert worker.env == {"OMP_NUM_THREADS": "10"}


# ── a dub's side: voxa.start_worker ──

def test_a_dub_of_the_console_uses_the_pool(pool, monkeypatch, tmp_path):
    made, endpoint = pool
    monkeypatch.setenv("VOXA_ENGINE_POOL", endpoint)
    worker, info = voxa.start_worker("voxcpm", tmp_path / "w.log", None, logging.getLogger())
    assert isinstance(worker, PoolWorker) and info["shared"] is True
    worker.close()


def test_a_dub_starts_its_own_worker_when_the_pool_is_gone(monkeypatch, tmp_path, caplog):
    import socket
    with socket.socket() as s:                       # a port nothing listens on
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setenv("VOXA_ENGINE_POOL", f"{port}:token")
    started = []

    class Own:
        def __init__(self, engine_id, log_path=None):
            started.append(engine_id)

        def start(self, **options):
            return {"ok": True, "sample_rate": 48000, "device": "cuda"}
    monkeypatch.setattr(voxa_engines, "Worker", Own)
    with caplog.at_level(logging.WARNING):
        worker, info = voxa.start_worker("voxcpm", tmp_path / "w.log", None,
                                         logging.getLogger())
    assert started == ["voxcpm"] and isinstance(worker, Own)
    assert "engine pool didn't answer" in caplog.text


def test_the_cli_starts_its_own_worker(monkeypatch, tmp_path):
    monkeypatch.delenv("VOXA_ENGINE_POOL", raising=False)

    class Own:
        def __init__(self, engine_id, log_path=None):
            pass

        def start(self, **options):
            return {"ok": True}
    monkeypatch.setattr(voxa_engines, "Worker", Own)
    worker, _ = voxa.start_worker("voxcpm", tmp_path / "w.log", None, logging.getLogger())
    assert isinstance(worker, Own)


# ── the server's side ──

def test_the_servers_dubs_are_told_where_the_pool_is(monkeypatch, tmp_path):
    import asyncio
    srv = pytest.importorskip("voxa_server")
    monkeypatch.setattr(srv, "read_settings", lambda: {})
    monkeypatch.setattr(srv, "ENGINE_POOL_ENDPOINT", "4567:secret")
    seen = {}

    async def launch(*cmd, **kwargs):
        seen.update(kwargs["env"])
        raise OSError("not launched in a test")
    monkeypatch.setattr(srv.asyncio, "create_subprocess_exec", launch)
    job = srv.Job(id="j", file_name="v.mp4", work_dir=tmp_path, config=srv.JobConfigModel(
        targetLang="tr", translator="google", tts="voxcpm"))
    asyncio.run(srv._run_job(job))
    assert seen["VOXA_ENGINE_POOL"] == "4567:secret"


def test_the_server_starts_the_pool_unless_told_not_to(monkeypatch, tmp_path):
    srv = pytest.importorskip("voxa_server")
    monkeypatch.setattr(srv, "WORKSPACE", tmp_path)
    monkeypatch.setattr(srv, "read_settings", lambda: {})
    monkeypatch.setattr(voxa, "effective_cpus", lambda: 12)
    monkeypatch.setenv("VOXA_NO_ENGINE_POOL", "1")
    assert srv.start_engine_pool() is None and srv.ENGINE_POOL is None
    monkeypatch.delenv("VOXA_NO_ENGINE_POOL")
    monkeypatch.delenv("OMP_NUM_THREADS", raising=False)
    try:
        assert srv.start_engine_pool().count(":") == 1
        threads = str(12 // srv.max_concurrent_jobs())
        assert srv.ENGINE_POOL.env["OMP_NUM_THREADS"] == threads
        assert srv.ENGINE_POOL.dubs_at_once is srv.max_concurrent_jobs
    finally:
        srv.stop_engine_pool()
    assert srv.ENGINE_POOL is None and srv.ENGINE_POOL_ENDPOINT is None
    monkeypatch.setenv("OMP_NUM_THREADS", "3")          # set by hand: the workers keep it
    try:
        srv.start_engine_pool()
        assert srv.ENGINE_POOL.env == {}
    finally:
        srv.stop_engine_pool()
