"""Engine workers that outlive the dubs using them (audit F-03), for `voxa serve`.

Without it every dub starts its own worker, so VoxCPM2 loads and compiles again for each one
(54 to 123 s on an A100) and three dubs at once hold three copies of the model. The pool runs
in the server: it keeps one group of workers per engine and load options (the device, the
model), started by the first dub that asks and closed after IDLE_SECONDS without a request.
Dubs reach it over a socket on 127.0.0.1, with a token the server hands to them alone in
POOL_ENV; PoolWorker has Worker's start(), request() and close(), so a dub doesn't tell them
apart.

How many workers a group has follows what one GPU did best (an A100,
benchmarks/results/2026-12-20-engines-*.json). VoxCPM2 voiced most lines a minute as one
process and fewer as two or three (-16%, -21%), so it has one, whatever the dubs. Chatterbox
kept the GPU 40% busy alone and voiced 1.78 times as many lines as two processes and 2.07
times as three, so it gets one worker per dub the server may run at once, up to MAX_WORKERS:
with two workers for three dubs, three dubs took 20% longer than with a worker each. Threads
sharing one model garbled both engines, so each worker answers one request at a time, and a
request waits for a free one.

A worker that dies fails the request it was on (the dub voices that line again, as it would
any failed take) and is started again for the next one.
"""
from __future__ import annotations

import hmac
import json
import os
import queue
import secrets
import socket
import socketserver
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from . import EngineError, Worker, get

POOL_ENV = "VOXA_ENGINE_POOL"          # "<port>:<token>", set for the server's dubs
IDLE_ENV = "VOXA_ENGINE_IDLE"          # seconds a group may sit unused before it is closed
IDLE_SECONDS = 600.0
MAX_WORKERS = {"voxcpm": 1, "chatterbox": 3}


def idle_seconds() -> float:
    try:
        return max(0.0, float(os.environ.get(IDLE_ENV, IDLE_SECONDS)))
    except ValueError:
        return IDLE_SECONDS


class _Group:
    """The workers of one engine with one set of load options."""

    def __init__(self, engine_id: str, options: dict, size: int,
                 make_worker: Callable[[int], Worker]):
        self.engine_id, self.options, self.size = engine_id, options, size
        self._make = make_worker
        self._free: "queue.Queue[Tuple[int, Optional[Worker]]]" = queue.Queue()
        self._workers: List[Optional[Worker]] = [None] * size
        self._busy = 0
        self._lock = threading.Lock()
        self.info: Optional[dict] = None
        self.last_used = time.monotonic()

    def _start(self, slot: int) -> Worker:
        worker = self._make(slot)
        info = worker.start(**self.options)
        self.info = self.info or info
        self._workers[slot] = worker
        return worker

    def load(self) -> dict:
        """The first worker started now, the rest as they are first needed; what it said."""
        with self._lock:
            if self.info is None:
                self._start(0)
                self._free.put((0, self._workers[0]))
                for slot in range(1, self.size):
                    self._free.put((slot, None))
        self.last_used = time.monotonic()
        return self.info

    def request(self, payload: dict) -> dict:
        slot, worker = self._free.get()
        with self._lock:
            self._busy += 1
        try:
            if worker is None or not worker.alive():
                if worker is not None:
                    worker.close()
                worker = self._start(slot)
            return worker.request(**payload)
        except EngineError as e:
            return {"ok": False, "error": str(e)}
        finally:
            self.last_used = time.monotonic()
            with self._lock:
                self._busy -= 1
            self._free.put((slot, worker))

    def idle_for(self) -> float:
        with self._lock:
            return 0.0 if self._busy else time.monotonic() - self.last_used

    def close(self) -> None:
        for worker in self._workers:
            if worker is not None:
                worker.close()
        self._workers = [None] * self.size


class EnginePool:
    """The server's workers. start() returns what its dubs get in POOL_ENV."""

    def __init__(self, log_dir: Path, env: Optional[Dict[str, str]] = None,
                 idle: Optional[float] = None, dubs_at_once: Callable[[], int] = lambda: 1,
                 make_worker: Optional[Callable[..., Worker]] = None):
        self.log_dir = Path(log_dir)
        self.env = env or {}
        self.idle = idle_seconds() if idle is None else idle
        self.dubs_at_once = dubs_at_once         # read when a group starts
        self._make_worker = make_worker or Worker
        self._groups: Dict[str, _Group] = {}
        self._lock = threading.Lock()
        self._token = secrets.token_hex(16)
        self._server: Optional[socketserver.ThreadingTCPServer] = None
        self._stop = threading.Event()

    # ── the groups ──
    def group(self, engine_id: str, options: dict) -> _Group:
        get(engine_id)                                   # an engine Voxa knows
        key = json.dumps([engine_id, options], sort_keys=True)
        with self._lock:
            if key not in self._groups:
                size = self.workers_for(engine_id)
                self.log_dir.mkdir(parents=True, exist_ok=True)

                def make(slot: int, engine_id=engine_id) -> Worker:
                    return self._make_worker(
                        engine_id, log_path=self.log_dir / f"{engine_id}-{slot + 1}.log",
                        env=self.env)
                self._groups[key] = _Group(engine_id, options, size, make)
            return self._groups[key]

    def workers_for(self, engine_id: str) -> int:
        """One per dub that may run at once, up to the engine's MAX_WORKERS."""
        return max(1, min(MAX_WORKERS.get(engine_id, 1), int(self.dubs_at_once())))

    def close_idle(self) -> List[str]:
        """Close the groups no dub has used for `idle` seconds; which engines they were."""
        closed = []
        with self._lock:
            for key, group in list(self._groups.items()):
                if group.info is not None and group.idle_for() >= self.idle:
                    group.close()
                    del self._groups[key]
                    closed.append(group.engine_id)
        return closed

    def status(self) -> List[dict]:
        with self._lock:
            return [{"engine": g.engine_id, "options": g.options, "workers": g.size,
                     "loaded": g.info is not None, "idleSeconds": round(g.idle_for())}
                    for g in self._groups.values()]

    # ── the socket ──
    def start(self) -> str:
        pool = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                pool._serve(self.rfile, self.wfile)

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True

        self._server = Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, name="engine-pool",
                         daemon=True).start()
        threading.Thread(target=self._reap, name="engine-pool-idle", daemon=True).start()
        return f"{self._server.server_address[1]}:{self._token}"

    def _reap(self) -> None:
        while not self._stop.wait(min(30.0, max(1.0, self.idle / 4))):
            self.close_idle()

    def _serve(self, rfile, wfile) -> None:
        try:
            self._converse(rfile, wfile)
        except OSError:
            pass                # the dub went away (stopped, or cancelled mid-line)

    def _converse(self, rfile, wfile) -> None:
        def reply(message: dict) -> None:
            wfile.write((json.dumps(message) + "\n").encode("utf-8"))
            wfile.flush()

        try:
            hello = json.loads(rfile.readline() or b"{}")
        except ValueError:
            return
        if not hmac.compare_digest(str(hello.get("token", "")), self._token):
            reply({"ok": False, "error": "the engine pool refused this token"})
            return
        try:
            group = self.group(hello.get("engine", ""), hello.get("options") or {})
            reply({"ok": True, **group.load()})
        except Exception as e:
            reply({"ok": False, "error": str(e)})
            return
        for line in rfile:
            try:
                payload = json.loads(line)
            except ValueError:
                continue
            if payload.get("cmd") in ("quit", "load"):
                reply({"ok": True})
                if payload.get("cmd") == "quit":
                    return
                continue
            reply(group.request(payload))

    def close(self) -> None:
        self._stop.set()
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        with self._lock:
            for group in self._groups.values():
                group.close()
            self._groups.clear()


class PoolWorker:
    """A dub's handle on the server's workers of one engine: Worker's start(), request() and
    close(), over the pool's socket. close() lets go of it; the worker stays loaded."""

    def __init__(self, engine_id: str, endpoint: str, log_path: Optional[Path] = None):
        self.engine = get(engine_id)
        port, _, self._token = endpoint.partition(":")
        self._address = ("127.0.0.1", int(port))
        self.log_path = log_path
        self._sock: Optional[socket.socket] = None
        self._file = None
        self._lock = threading.Lock()

    def _exchange(self, message: dict) -> dict:
        assert self._file is not None
        self._file.write((json.dumps(message) + "\n").encode("utf-8"))
        self._file.flush()
        line = self._file.readline()
        if not line:
            raise EngineError(f"The shared {self.engine.label} worker went away")
        return json.loads(line)

    def start(self, **options) -> dict:
        try:
            self._sock = socket.create_connection(self._address, timeout=10)
        except OSError as e:
            raise EngineError(f"The engine pool isn't answering ({e})") from e
        self._sock.settimeout(None)                     # loading a model takes minutes
        self._file = self._sock.makefile("rwb")
        reply = self._exchange({"token": self._token, "engine": self.engine.id,
                                "options": options})
        if not reply.get("ok"):
            self.close()
            raise EngineError(f"{self.engine.label}: {reply.get('error', 'failed')}")
        reply.pop("ok", None)
        return {"ok": True, **reply, "shared": True}

    def request(self, on_progress=None, **payload) -> dict:
        if self._file is None:
            raise EngineError(f"The shared {self.engine.label} worker isn't connected")
        with self._lock:
            try:
                reply = self._exchange(payload)
            except OSError as e:
                raise EngineError(f"The shared {self.engine.label} worker stopped ({e})") from e
        if not reply.get("ok"):
            raise EngineError(f"{self.engine.label}: {reply.get('error', 'failed')}")
        return reply

    def close(self) -> None:
        if self._file is not None:
            try:
                with self._lock:
                    self._exchange({"cmd": "quit"})
            except Exception:
                pass
        for handle in (self._file, self._sock):
            try:
                if handle is not None:
                    handle.close()
            except OSError:
                pass
        self._file = self._sock = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
