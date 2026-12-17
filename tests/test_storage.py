"""Disk (audit WP-04): an upload is kept once and turned away when it can't fit, a dub removed
with its files takes its work dir, the console says what Voxa keeps and cleans up old dubs,
and `voxa clean` finds the work dirs the CLI left."""
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

import voxa
import voxa_server as srv


@pytest.fixture
def ws(tmp_path, monkeypatch):
    """voxa_server with its workspace in tmp_path, no jobs, and jobs that don't run."""
    root = tmp_path / ".voxa_serve"
    monkeypatch.setattr(srv, "WORKSPACE", root)
    monkeypatch.setattr(srv, "UPLOAD_DIR", root / "uploads")
    monkeypatch.setattr(srv, "JOBS_DIR", root / "jobs")
    monkeypatch.setattr(srv, "SETTINGS_FILE", root / "settings.json")
    monkeypatch.setattr(srv, "JOBS", {})
    monkeypatch.setattr(srv, "UPLOADS", {})
    monkeypatch.setattr(srv, "UPLOAD_HASHES", {})
    monkeypatch.setattr(srv, "_start_job", lambda job: None)
    srv.app.dependency_overrides[srv.require_local] = lambda: None
    yield root
    srv.app.dependency_overrides.pop(srv.require_local, None)


@pytest.fixture
def client(ws):
    return TestClient(srv.app)


def _upload(client, data=b"v" * 2000, name="talk.mp4"):
    return client.post("/api/upload", files={"file": (name, data, "video/mp4")})


def _job(client, file_id, lang="az"):
    reply = client.post("/api/jobs", json={"fileId": file_id, "config": {
        "targetLang": lang, "translator": "google", "tts": "edge"}})
    assert reply.status_code == 200, reply.text
    return srv.JOBS[reply.json()["jobId"]]


# ── an upload ──

def test_a_dubbed_upload_is_kept_once_in_its_work_dir(client, ws):
    file_id = _upload(client).json()["fileId"]
    job = _job(client, file_id)
    assert list((ws / "uploads").iterdir()) == []                 # moved, not copied
    assert (job.work_dir / "talk.mp4").read_bytes() == b"v" * 2000
    second = _job(client, file_id, "tr")                          # another language of it
    assert second.work_dir == job.work_dir


def test_the_same_video_uploaded_again_leaves_nothing_behind(client, ws):
    first = _job(client, _upload(client).json()["fileId"])
    again = _job(client, _upload(client).json()["fileId"])
    assert again.work_dir == first.work_dir
    assert list((ws / "uploads").iterdir()) == []


def test_an_upload_over_the_limit_is_turned_away_before_it_is_read(client, ws, monkeypatch):
    monkeypatch.setattr(srv, "upload_limit_bytes", lambda settings=None: 1000)
    reply = _upload(client)
    assert reply.status_code == 413 and "Settings → Performance" in reply.json()["detail"]
    assert not (ws / "uploads").exists() or list((ws / "uploads").iterdir()) == []


def test_an_upload_the_disk_has_no_room_for_is_turned_away(client, ws, monkeypatch):
    monkeypatch.setattr(srv, "disk_free", lambda: 10)
    reply = _upload(client)
    assert reply.status_code == 507 and "Free some space" in reply.json()["detail"]


def test_an_upload_without_a_length_stops_at_the_limit(client, ws, monkeypatch):
    monkeypatch.setattr(srv, "upload_refusal", lambda size: None)   # as with no Content-Length
    monkeypatch.setattr(srv, "upload_limit_bytes", lambda settings=None: 1000)
    reply = _upload(client)
    assert reply.status_code == 413
    assert list((ws / "uploads").iterdir()) == []                 # the part read is gone


def test_the_limit_is_a_setting(client, ws):
    assert srv.upload_limit_bytes() == 20 * (1 << 30)
    assert client.put("/api/settings", json={"advanced": {"maxUploadGB": 5}}).status_code == 200
    assert srv.upload_limit_bytes() == 5 * (1 << 30)
    for bad in (0, 5000, "10", 2.5, True):
        assert client.put("/api/settings",
                          json={"advanced": {"maxUploadGB": bad}}).status_code == 422


def test_uploads_no_dub_took_are_cleared_after_a_day(ws):
    (ws / "uploads").mkdir(parents=True)
    old, new = ws / "uploads" / "a_old.mp4", ws / "uploads" / "b_new.mp4"
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    day_ago = time.time() - 2 * 86400
    os.utime(old, (day_ago, day_ago))
    assert srv.prune_uploads() == 1
    assert not old.exists() and new.exists()


# ── removing dubs ──

def _done(job, days_ago=0):
    job.status = "done"
    job.finished_at = time.time() - days_ago * 86400
    return job


def test_a_dub_removed_with_its_files_takes_its_work_dir_once_no_other_uses_it(client, ws):
    file_id = _upload(client).json()["fileId"]
    az, tr = _done(_job(client, file_id)), _done(_job(client, file_id, "tr"))
    work = az.work_dir
    client.delete(f"/api/jobs/{az.id}", params={"files": True})
    assert work.is_dir()                       # the Turkish dub still uses it
    removed = client.delete(f"/api/jobs/{tr.id}", params={"files": True}).json()
    assert not work.exists() and f"{work.name}/" in removed["removedFiles"]


def test_a_dub_removed_without_its_files_leaves_its_work_dir(client, ws):
    job = _done(_job(client, _upload(client).json()["fileId"]))
    client.delete(f"/api/jobs/{job.id}")
    assert job.work_dir.is_dir()


# ── what Voxa keeps, and cleaning up ──

def test_the_console_learns_what_voxa_keeps_and_what_the_disk_has_free(client, ws):
    _job(client, _upload(client).json()["fileId"])
    report = client.get("/api/storage").json()
    assert report["parts"]["dubs"] >= 2000 and report["parts"]["uploads"] == 0
    assert report["total"] == sum(report["parts"].values())
    assert report["diskFree"] > 0 and report["uploadLimit"] == 20 * (1 << 30)


def test_cleaning_up_says_what_would_go_then_removes_only_the_old(client, ws):
    old = _done(_job(client, _upload(client, b"o" * 3000, "old.mp4").json()["fileId"]), 40)
    new = _done(_job(client, _upload(client, b"n" * 3000, "new.mp4").json()["fileId"]), 2)
    stray = ws / "jobs" / "leftover"
    stray.mkdir()
    (stray / "x.wav").write_bytes(b"s" * 500)
    long_ago = time.time() - 60 * 86400
    os.utime(stray, (long_ago, long_ago))

    plan = client.post("/api/storage/clean", json={"olderThanDays": 30}).json()
    assert plan == {"dubs": 1, "folders": 1, "bytes": 3500, "done": False}
    assert old.id in srv.JOBS and stray.exists()                 # a dry run deletes nothing

    done = client.post("/api/storage/clean", json={"olderThanDays": 30, "dryRun": False}).json()
    assert done["done"] is True
    assert old.id not in srv.JOBS and not old.work_dir.exists() and not stray.exists()
    assert new.id in srv.JOBS and new.work_dir.is_dir()


def test_cleaning_up_is_for_this_machine_only(ws):
    srv.app.dependency_overrides.pop(srv.require_local, None)
    reply = TestClient(srv.app).post("/api/storage/clean", json={"dryRun": False})
    assert reply.status_code == 403


# ── voxa clean ──

def _work(root, name, days_ago=0, voxa_made=True):
    path = root / f"{name}_work"
    path.mkdir(parents=True)
    (path / "audio.wav").write_bytes(b"a" * 1000)
    if voxa_made:
        state = path / "state.json"
        state.write_text(json.dumps({"steps_completed": []}), encoding="utf-8")
        then = time.time() - days_ago * 86400
        os.utime(state, (then, then))
    return path


def test_voxa_clean_finds_only_voxa_work_dirs_old_enough(tmp_path):
    old = _work(tmp_path, "talk", 40)
    _work(tmp_path, "fresh", 1)
    _work(tmp_path / "course", "lesson", 50)
    _work(tmp_path, "mine", 90, voxa_made=False)              # not Voxa's: no state.json
    found = voxa.find_work_dirs(tmp_path, older_than_days=30)
    assert [p.name for p, _, _ in found] == ["lesson_work", "talk_work"]
    assert all(size == 1000 + len('{"steps_completed": []}') for _, size, _ in found)
    assert old in [p for p, _, _ in found]


def test_voxa_clean_lists_and_deletes_only_when_asked(tmp_path, capsys):
    work = _work(tmp_path, "talk", 40)
    assert voxa.clean_cli([str(tmp_path)]) == 0
    assert work.exists() and "--yes" in capsys.readouterr().out
    assert voxa.clean_cli([str(tmp_path), "--older-than", "60", "--yes"]) == 0
    assert work.exists()                                       # not that old
    assert voxa.clean_cli([str(tmp_path), "--yes"]) == 0
    assert not work.exists() and "Deleted 1 work dir" in capsys.readouterr().out
