"""Running Voxa on a server (audit F-08, F-10): one folder for everything (VOXA_HOME), a dub
held while the disk is short, finished dubs as one ZIP, a dub's files removed some hours
after its video was downloaded, and `voxa cloud setup`."""
import asyncio
import io
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

import voxa
import voxa_engines

srv = pytest.importorskip("voxa_server")


# ── VOXA_HOME ──

def test_without_voxa_home_everything_stays_where_it_was(monkeypatch):
    monkeypatch.delenv("VOXA_HOME", raising=False)
    monkeypatch.delenv("VOXA_ENGINES_DIR", raising=False)
    assert voxa.voxa_home() == Path.home() / ".voxa"
    assert voxa.default_env_file() == ".env"
    assert voxa_engines.engines_dir() == Path.home() / ".voxa" / "engines"


def test_voxa_home_holds_the_keys_engines_and_caches(tmp_path, monkeypatch):
    monkeypatch.setenv("VOXA_HOME", str(tmp_path))
    monkeypatch.delenv("VOXA_ENGINES_DIR", raising=False)
    for name in ("XDG_CACHE_HOME", "TORCH_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HF_HOME", "/kept/as/set")
    assert voxa.voxa_home() == tmp_path
    assert voxa.default_env_file() == str(tmp_path / ".env")
    assert voxa_engines.engines_dir() == tmp_path / "engines"
    voxa.apply_voxa_home()
    assert os.environ["XDG_CACHE_HOME"] == str(tmp_path / "cache")
    assert os.environ["TORCH_HOME"] == str(tmp_path / "cache" / "torch")
    assert os.environ["HF_HOME"] == "/kept/as/set"           # set already: kept
    monkeypatch.setenv("VOXA_ENGINES_DIR", str(tmp_path / "elsewhere"))
    assert voxa_engines.engines_dir() == tmp_path / "elsewhere"


def test_the_console_keeps_its_folder_and_keys_in_voxa_home(tmp_path):
    env = {**os.environ, "VOXA_HOME": str(tmp_path)}
    out = subprocess.run(
        [sys.executable, "-c",
         "import voxa_server as s; print(s.WORKSPACE); print(s.ENV_FILE)"],
        capture_output=True, text=True, env=env, cwd=Path(__file__).resolve().parent.parent)
    assert out.stdout.split() == [str(tmp_path / "serve"), str(tmp_path / ".env")]


# ── the disk guard ──

def _job(tmp_path, name="talk.mp4", size=0, job_id="job1"):
    work = tmp_path / job_id
    work.mkdir(parents=True, exist_ok=True)
    if size:
        with open(work / name, "wb") as f:
            f.truncate(size)
    return srv.Job(id=job_id, file_name=name, work_dir=work, config=srv.JobConfigModel(
        targetLang="tr", translator="google", tts="edge"))


GB = 1 << 30


def test_a_dub_waits_while_the_disk_has_less_than_5_gb_or_twice_its_video(tmp_path):
    job = _job(tmp_path, size=4 * GB)              # sparse: a 4 GB video
    assert srv.disk_shortfall(job, free=20 * GB, settings={}) is None
    assert "needs 8.0 GB" in srv.disk_shortfall(job, free=6 * GB, settings={})
    small = _job(tmp_path, job_id="job2")
    assert "needs 5.0 GB" in srv.disk_shortfall(small, free=4 * GB, settings={})
    assert srv.disk_shortfall(small, free=4 * GB,
                              settings={"advanced": {"minFreeGB": 2}}) is None


def test_a_waiting_dub_says_why_once_and_starts_when_there_is_room(tmp_path, monkeypatch):
    job = _job(tmp_path)
    answers = iter(["Waiting for disk space: 1.0 GB free", "Waiting for disk space: 1.1 GB free",
                    None])
    monkeypatch.setattr(srv, "disk_shortfall", lambda j: next(answers))
    monkeypatch.setattr(srv, "DISK_RECHECK_S", 0)
    asyncio.run(srv._wait_for_disk(job))
    lines = [e["line"] for e in job.events]
    assert len(lines) == 2 and "Waiting for disk space" in lines[0]
    assert "room again" in lines[1] and job.waiting is None


# ── finished dubs as one ZIP, and cleaning after download ──

@pytest.fixture
def console(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(srv, "WORKSPACE", tmp_path)
    monkeypatch.setattr(srv, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(srv, "JOBS", {})
    srv.app.dependency_overrides[srv.require_local] = lambda: None
    try:
        yield TestClient(srv.app)
    finally:
        srv.app.dependency_overrides.pop(srv.require_local, None)


def _finished(tmp_path, job_id, name):
    job = _job(tmp_path, name=name, job_id=job_id)
    job.status = "done"
    job.result_video = job.work_dir / f"{Path(name).stem}_tr.mp4"
    job.result_video.write_bytes(b"video of " + job_id.encode() * 1000)
    job.result_srt = job.work_dir / f"{Path(name).stem}_tr.srt"
    job.result_srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nMerhaba\n", encoding="utf-8")
    srv.JOBS[job_id] = job
    return job


def test_finished_dubs_download_as_one_zip(console, tmp_path):
    a = _finished(tmp_path, "aaaaaaaa1", "talk.mp4")
    b = _finished(tmp_path, "bbbbbbbb2", "talk.mp4")             # the same name, kept apart
    queued = _job(tmp_path, job_id="ccccc3")
    srv.JOBS["ccccc3"] = queued
    response = console.get("/api/results.zip", params={"ids": "aaaaaaaa1,bbbbbbbb2,ccccc3,x"})
    assert response.status_code == 200
    assert response.headers["content-disposition"].endswith('filename="voxa-dubs.zip"')
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert sorted(archive.namelist()) == [
        "talk-aaaaaaaa/talk_tr.mp4", "talk-aaaaaaaa/talk_tr.srt",
        "talk-bbbbbbbb/talk_tr.mp4", "talk-bbbbbbbb/talk_tr.srt"]
    assert archive.read("talk-aaaaaaaa/talk_tr.mp4") == a.result_video.read_bytes()
    assert a.downloaded_at and b.downloaded_at and queued.downloaded_at is None
    assert console.get("/api/results.zip", params={"ids": "ccccc3"}).status_code == 404


def test_playing_a_dub_isnt_downloading_it(console, tmp_path):
    job = _finished(tmp_path, "aaaaaaaa1", "talk.mp4")
    assert console.get("/api/jobs/aaaaaaaa1/result/video").status_code == 200
    assert job.downloaded_at is None
    assert console.get("/api/jobs/aaaaaaaa1/result/video?download=1").status_code == 200
    assert job.downloaded_at is not None


def test_dubs_go_the_set_hours_after_their_video_was_downloaded(console, tmp_path):
    old = _finished(tmp_path, "aaaaaaaa1", "old.mp4")
    new = _finished(tmp_path, "bbbbbbbb2", "new.mp4")
    running = _finished(tmp_path, "cccccccc3", "run.mp4")
    now = time.time()
    old.downloaded_at, new.downloaded_at = now - 3 * 3600, now - 600
    running.downloaded_at, running.status = now - 3 * 3600, "running"
    settings = {"advanced": {"cleanAfterDownloadHours": 2}}
    assert srv.due_for_cleaning(now, settings) == [old]
    assert srv.due_for_cleaning(now, {}) == []                     # off by default


def test_the_storage_settings_are_checked(console):
    for body in ({"minFreeGB": 0}, {"minFreeGB": "5"}, {"cleanAfterDownloadHours": 0},
                 {"cleanAfterDownloadHours": True}):
        assert console.put("/api/settings", json={"advanced": body}).status_code == 422
    saved = console.put("/api/settings", json={"advanced": {"minFreeGB": 20,
                                                             "cleanAfterDownloadHours": 24}})
    assert saved.json()["advanced"]["minFreeGB"] == 20
    assert srv.min_free_bytes() == 20 * GB and srv.clean_after_download_hours() == 24


# ── voxa cloud setup ──

def test_cloud_setup_makes_the_home_the_keys_and_a_script_that_keeps_serve_running(
        tmp_path, capsys, monkeypatch):
    keys = tmp_path / "keys.env"
    keys.write_text("OPENAI_API_KEY=sk-test-not-real\n# a note\nHF_TOKEN=hf-test\n",
                    encoding="utf-8")
    home = tmp_path / "home"
    monkeypatch.setattr(voxa, "_has_module", lambda name: True)    # fastapi and uvicorn
    assert voxa.cloud_cli(["setup", "--home", str(home), "--env-file", str(keys),
                           "--port", "8100"]) == 0
    out = capsys.readouterr().out
    saved = (home / ".env").read_text(encoding="utf-8")
    assert saved.startswith(keys.read_text(encoding="utf-8"))
    token = [line for line in saved.splitlines() if line.startswith("VOXA_TOKEN=")]
    assert len(token) == 1 and len(token[0]) > 30            # a token that outlives restarts
    assert "OPENAI_API_KEY, HF_TOKEN, VOXA_TOKEN" in out
    assert "sk-test" not in out and token[0].split("=")[1] not in out  # names, not values
    script = (home / "voxa-serve.sh").read_text(encoding="utf-8")
    assert f"export VOXA_HOME='{home.as_posix()}'" in script
    assert "serve --host 0.0.0.0 --port 8100" in script and "while true" in script
    if os.name == "posix":
        assert (home / ".env").stat().st_mode & 0o777 == 0o600
        assert (home / "voxa-serve.sh").stat().st_mode & 0o111
    # run again: the keys already there are kept
    keys.write_text("OPENAI_API_KEY=other\n", encoding="utf-8")
    voxa.cloud_cli(["setup", "--home", str(home), "--env-file", str(keys)])
    again = (home / ".env").read_text(encoding="utf-8")
    assert "HF_TOKEN" in again and again.count("VOXA_TOKEN=") == 1 and token[0] in again


def test_cloud_setup_stops_when_serve_cant_run(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(voxa, "_has_module", lambda name: name != "uvicorn")
    assert voxa.cloud_cli(["setup", "--home", str(tmp_path / "home")]) == 1
    assert "needs uvicorn" in capsys.readouterr().out
    assert not (tmp_path / "home").exists()


def test_dubs_with_room_reach_the_queue_in_the_order_they_came(tmp_path):
    """The disk check mustn't let a later dub overtake: it runs before the queue, in order."""
    first, second = _job(tmp_path, job_id="first"), _job(tmp_path, job_id="second")
    order = []

    async def main():
        async def go(job):
            await srv._wait_for_disk(job)
            order.append(job.id)
        await asyncio.gather(go(first), go(second))
    asyncio.run(main())
    assert order == ["first", "second"]
