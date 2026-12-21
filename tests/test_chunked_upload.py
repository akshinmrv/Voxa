"""Chunked uploads (audit F-07): a video sent in pieces, in any order and several at once, is
checked chunk by chunk, survives a restart of the server, and ends as an upload a dub takes."""
import hashlib
import os
import time

import pytest
from fastapi.testclient import TestClient

import voxa_server as srv


@pytest.fixture
def ws(tmp_path, monkeypatch):
    root = tmp_path / ".voxa_serve"
    monkeypatch.setattr(srv, "WORKSPACE", root)
    monkeypatch.setattr(srv, "UPLOAD_DIR", root / "uploads")
    monkeypatch.setattr(srv, "JOBS_DIR", root / "jobs")
    monkeypatch.setattr(srv, "SETTINGS_FILE", root / "settings.json")
    monkeypatch.setattr(srv, "JOBS", {})
    monkeypatch.setattr(srv, "UPLOADS", {})
    monkeypatch.setattr(srv, "UPLOAD_HASHES", {})
    monkeypatch.setattr(srv, "_start_job", lambda job: None)
    monkeypatch.setattr(srv, "CHUNK_BYTES", 1000)          # small chunks, a small video
    srv.app.dependency_overrides[srv.require_local] = lambda: None
    yield root
    srv.app.dependency_overrides.pop(srv.require_local, None)


@pytest.fixture
def client(ws):
    return TestClient(srv.app)


VIDEO = bytes(range(256)) * 14          # 3584 bytes: chunks of 1000, 1000, 1000, 584


def _open(client, data=VIDEO, name="talk.mp4"):
    reply = client.post("/api/uploads", json={"fileName": name, "size": len(data)})
    assert reply.status_code == 200, reply.text
    return reply.json()


def _put(client, upload_id, n, data=VIDEO, sha=True, size=1000):
    piece = data[n * size:(n + 1) * size]
    headers = {"X-Chunk-Sha256": hashlib.sha256(piece).hexdigest()} if sha else {}
    return client.put(f"/api/uploads/{upload_id}/{n}", content=piece, headers=headers)


def test_chunks_in_any_order_make_the_video(client, ws):
    session = _open(client)
    assert session["chunks"] == 4 and session["chunkSize"] == 1000
    assert session["received"] == []
    for n in (3, 1, 0, 2):
        assert _put(client, session["uploadId"], n).status_code == 200
    done = client.post(f"/api/uploads/{session['uploadId']}/complete").json()
    path = srv.UPLOADS[done["fileId"]]
    assert path.read_bytes() == VIDEO
    assert done == {"fileId": session["uploadId"], "fileName": "talk.mp4", "size": len(VIDEO)}
    assert srv.UPLOAD_HASHES[done["fileId"]] == hashlib.sha256(VIDEO).hexdigest()
    assert not (ws / "uploads" / "parts" / session["uploadId"]).exists()   # nothing left


def test_a_dub_takes_a_chunked_upload_like_any_other(client, ws):
    session = _open(client)
    for n in range(4):
        _put(client, session["uploadId"], n)
    file_id = client.post(f"/api/uploads/{session['uploadId']}/complete").json()["fileId"]
    reply = client.post("/api/jobs", json={"fileId": file_id, "config": {
        "targetLang": "az", "translator": "google", "tts": "edge"}})
    assert reply.status_code == 200, reply.text
    job = srv.JOBS[reply.json()["jobId"]]
    assert (job.work_dir / "talk.mp4").read_bytes() == VIDEO


def test_the_same_video_sent_whole_or_in_chunks_shares_its_work_dir(client, ws):
    """The work dir is keyed by the video's sha256, so its transcription is reused."""
    whole = client.post("/api/upload", files={"file": ("talk.mp4", VIDEO, "video/mp4")})
    session = _open(client)
    for n in range(4):
        _put(client, session["uploadId"], n)
    chunked = client.post(f"/api/uploads/{session['uploadId']}/complete").json()["fileId"]
    assert srv.UPLOAD_HASHES[chunked] == srv.UPLOAD_HASHES[whole.json()["fileId"]]


def test_a_changed_chunk_is_refused_and_not_counted(client):
    session = _open(client)
    bad = client.put(f"/api/uploads/{session['uploadId']}/0", content=b"x" * 1000,
                     headers={"X-Chunk-Sha256": hashlib.sha256(VIDEO[:1000]).hexdigest()})
    assert bad.status_code == 400 and "sha256" in bad.json()["detail"]
    assert client.get(f"/api/uploads/{session['uploadId']}").json()["received"] == []
    assert _put(client, session["uploadId"], 0).status_code == 200     # sent again, it counts


def test_a_short_or_long_chunk_is_refused(client):
    session = _open(client)
    short = client.put(f"/api/uploads/{session['uploadId']}/0", content=VIDEO[:400])
    assert short.status_code == 400 and "400 of its 1000" in short.json()["detail"]
    long = client.put(f"/api/uploads/{session['uploadId']}/3", content=VIDEO[:1000])
    assert long.status_code == 413                                      # the last is 584
    assert client.put(f"/api/uploads/{session['uploadId']}/4", content=b"x").status_code == 400
    assert client.get(f"/api/uploads/{session['uploadId']}").json()["received"] == []


def test_a_chunk_without_its_hash_is_taken(client):
    """A browser without crypto.subtle (plain http on another computer) can't hash."""
    session = _open(client)
    for n in range(4):
        assert _put(client, session["uploadId"], n, sha=False).status_code == 200
    done = client.post(f"/api/uploads/{session['uploadId']}/complete")
    assert srv.UPLOADS[done.json()["fileId"]].read_bytes() == VIDEO


def test_the_same_chunk_twice_counts_once(client):
    session = _open(client)
    _put(client, session["uploadId"], 1)
    again = _put(client, session["uploadId"], 1)
    assert again.json()["received"] == 1


def test_complete_with_a_chunk_missing_says_how_many(client):
    session = _open(client)
    for n in (0, 1, 3):
        _put(client, session["uploadId"], n)
    reply = client.post(f"/api/uploads/{session['uploadId']}/complete")
    assert reply.status_code == 409 and "1 of 4" in reply.json()["detail"]
    status = client.get(f"/api/uploads/{session['uploadId']}").json()
    assert status["received"] == [0, 1, 3]


def test_complete_asked_twice_gives_the_same_file(client):
    session = _open(client)
    for n in range(4):
        _put(client, session["uploadId"], n)
    first = client.post(f"/api/uploads/{session['uploadId']}/complete").json()
    second = client.post(f"/api/uploads/{session['uploadId']}/complete").json()
    assert first == second


def test_an_upload_goes_on_after_the_server_restarts(client, monkeypatch):
    """The session is on disk: a new server process knows which chunks it has."""
    session = _open(client)
    _put(client, session["uploadId"], 0)
    _put(client, session["uploadId"], 2)
    monkeypatch.setattr(srv, "UPLOADS", {})             # what a restart forgets
    monkeypatch.setattr(srv, "UPLOAD_HASHES", {})
    fresh = TestClient(srv.app)
    assert fresh.get(f"/api/uploads/{session['uploadId']}").json()["received"] == [0, 2]
    for n in (1, 3):
        _put(fresh, session["uploadId"], n)
    done = fresh.post(f"/api/uploads/{session['uploadId']}/complete").json()
    assert srv.UPLOADS[done["fileId"]].read_bytes() == VIDEO


def test_too_big_a_video_is_turned_away_before_a_chunk(client, ws):
    too_big = srv.upload_limit_bytes() + 1
    reply = client.post("/api/uploads", json={"fileName": "huge.mp4", "size": too_big})
    assert reply.status_code == 413
    assert not (ws / "uploads" / "parts").exists() or not any((ws / "uploads" / "parts").iterdir())


def test_a_video_the_disk_cant_hold_is_turned_away(client, monkeypatch):
    monkeypatch.setattr(srv, "disk_free", lambda: 10 << 20)
    reply = client.post("/api/uploads", json={"fileName": "talk.mp4", "size": 8 << 20})
    assert reply.status_code == 507


def test_an_empty_video_is_refused(client):
    assert client.post("/api/uploads", json={"fileName": "a.mp4", "size": 0}).status_code == 400


def test_an_unknown_or_malformed_upload_is_404(client):
    assert client.get("/api/uploads/" + "0" * 32).status_code == 404
    assert client.get("/api/uploads/..%2F..%2Fsettings").status_code == 404
    assert client.put("/api/uploads/nothex/0", content=b"x").status_code == 404


def test_the_name_is_made_safe(client):
    session = _open(client, name="../../evil name.mp4")
    assert session["fileName"] == "evil_name.mp4"


def test_a_cancelled_upload_leaves_nothing(client, ws):
    session = _open(client)
    _put(client, session["uploadId"], 0)
    assert client.delete(f"/api/uploads/{session['uploadId']}").status_code == 200
    assert not (ws / "uploads" / "parts" / session["uploadId"]).exists()
    assert client.get(f"/api/uploads/{session['uploadId']}").status_code == 404


def test_an_upload_left_a_day_is_pruned(client, ws):
    old, new = _open(client), _open(client)
    folder = ws / "uploads" / "parts" / old["uploadId"]
    day_ago = time.time() - srv.LEFTOVER_UPLOAD_AGE_S - 60
    for path in [folder, *folder.iterdir()]:
        os.utime(path, (day_ago, day_ago))
    assert srv.prune_uploads() == 1
    assert not folder.exists()
    assert (ws / "uploads" / "parts" / new["uploadId"]).exists()
