"""A file's own link (audit F-07): a direct link, a Google Drive file or an S3 object is
downloaded without yt-dlp, goes on from where a dropped connection left it, and a web page in
place of the file is an error rather than a "video"."""
import http.server
import threading
from types import SimpleNamespace

import pytest

import voxa

VIDEO = bytes(range(256)) * 4096          # 1 MiB


# ── which links are a file's own ──

@pytest.mark.parametrize("url, want", [
    ("https://drive.google.com/file/d/1AbCdEfGhIjKlMnOp/view?usp=sharing",
     "https://drive.usercontent.google.com/download?id=1AbCdEfGhIjKlMnOp"
     "&export=download&confirm=t"),
    ("https://drive.google.com/open?id=1AbCdEfGhIjKlMnOp",
     "https://drive.usercontent.google.com/download?id=1AbCdEfGhIjKlMnOp"
     "&export=download&confirm=t"),
    ("https://drive.google.com/uc?export=download&id=1AbCdEfGhIjKlMnOp",
     "https://drive.usercontent.google.com/download?id=1AbCdEfGhIjKlMnOp"
     "&export=download&confirm=t"),
    ("https://youtube.com/watch?v=abc", None),
    ("https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOp", None),   # a folder: no
])
def test_drive_links(url, want):
    assert voxa.drive_download_url(url) == want


def test_s3_links():
    assert voxa.s3_https_url("s3://talks/2026/a b.mp4") == \
        "https://talks.s3.amazonaws.com/2026/a%20b.mp4"
    assert voxa.s3_https_url("s3://my.talks/a.mp4") == \
        "https://s3.amazonaws.com/my.talks/a.mp4"            # dots: the cert wouldn't match
    with pytest.raises(voxa.VideoDownloadError):
        voxa.s3_https_url("s3://only-a-bucket")


@pytest.mark.parametrize("url, direct", [
    ("https://cdn.example.com/talk.MP4", True),
    ("https://bucket.s3.eu-west-1.amazonaws.com/v?X-Amz-Signature=ab&X-Amz-Expires=60", True),
    ("https://storage.googleapis.com/b/v?X-Goog-Signature=ab", True),
    ("https://acct.blob.core.windows.net/c/v?sv=2024&sig=ab", True),
    ("https://bucket.s3.amazonaws.com/talk", True),
    ("s3://bucket/talk.mp4", True),
    ("https://www.youtube.com/watch?v=abc", False),
    ("https://vimeo.com/12345", False),
])
def test_direct_source(url, direct):
    assert (voxa.direct_source(url) is not None) is direct


def test_a_files_own_link_needs_no_ytdlp(monkeypatch):
    monkeypatch.setattr(voxa, "_ytdlp_available", lambda: False)

    def blockers(url):
        args = SimpleNamespace(translator="google", tts="edge", voice_sample=None,
                               openai_tts_base_url=None, videos=[url])
        return [b for b in voxa.plan_blockers(args) if "yt-dlp" in b]

    assert blockers("https://cdn.example.com/talk.mp4") == []
    assert blockers("s3://bucket/talk.mp4") == []
    assert blockers("https://www.youtube.com/watch?v=abc")


def test_resolve_sends_a_files_link_past_ytdlp(monkeypatch, tmp_path):
    monkeypatch.setattr(voxa, "download_video", lambda u, d: pytest.fail("used yt-dlp"))
    monkeypatch.setattr(voxa, "fetch_direct",
                        lambda url, dest, log=print: tmp_path / "talk.mp4")
    assert voxa._resolve_video_inputs(["https://cdn.example.com/talk.mp4"], tmp_path) == \
        [str(tmp_path / "talk.mp4")]


# ── downloading ──

class _Files(http.server.BaseHTTPRequestHandler):
    """Serves VIDEO with Range; the test sets how it misbehaves."""
    drop_after = None          # bytes of the first answer before the connection is cut
    html = False
    status = 200
    ranges = []
    disposition = None
    honour_range = True

    def log_message(self, *a):
        pass

    def do_GET(self):
        cls = type(self)
        cls.ranges.append(self.headers.get("Range"))
        if cls.status != 200:
            self.send_error(cls.status)
            return
        if cls.html:
            body = b"<html>Sign in</html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        start = 0
        wanted = self.headers.get("Range")
        if wanted and cls.honour_range:
            start = int(wanted.split("=")[1].split("-")[0])
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(VIDEO) - 1}/{len(VIDEO)}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(len(VIDEO) - start))
        if cls.disposition:
            self.send_header("Content-Disposition", cls.disposition)
        self.end_headers()
        body = VIDEO[start:]
        if cls.drop_after is not None:
            body, cls.drop_after = body[:cls.drop_after], None
            self.wfile.write(body)
            self.wfile.flush()
            self.connection.shutdown(2)          # the link drops mid-file
            return
        self.wfile.write(body)


@pytest.fixture
def files():
    handler = type("Handler", (_Files,), {"ranges": []})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield handler, f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def _fetch(url, dest):
    return voxa.fetch_direct(url, dest, log=lambda line: None, sleep=lambda s: None)


def test_a_direct_link_is_downloaded(files, tmp_path):
    handler, base = files
    path = _fetch(f"{base}/talks/keynote.mp4", tmp_path)
    assert path == tmp_path / "keynote.mp4" and path.read_bytes() == VIDEO
    assert list(tmp_path.glob("*.part")) == []


def test_a_dropped_connection_goes_on_from_where_it_stopped(files, tmp_path):
    handler, base = files
    handler.drop_after = 300_000
    path = _fetch(f"{base}/keynote.mp4", tmp_path)
    assert path.read_bytes() == VIDEO
    assert handler.ranges == [None, "bytes=300000-"]            # the rest, not all again


def test_a_server_that_ignores_range_starts_over(files, tmp_path):
    handler, base = files
    handler.drop_after = 300_000
    handler.honour_range = False
    assert _fetch(f"{base}/keynote.mp4", tmp_path).read_bytes() == VIDEO


def test_a_file_downloaded_before_is_reused(files, tmp_path):
    handler, base = files
    _fetch(f"{base}/keynote.mp4", tmp_path)
    _fetch(f"{base}/keynote.mp4", tmp_path)
    assert handler.ranges == [None]


def test_the_servers_name_for_the_file_is_used(files, tmp_path):
    handler, base = files
    handler.disposition = "attachment; filename*=UTF-8''Konfrans%20%C3%A7%C4%B1x%C4%B1%C5%9F.mov"
    assert _fetch(f"{base}/download?id=1", tmp_path).name == "Konfrans çıxış.mov"


def test_a_name_without_a_video_extension_gets_one(files, tmp_path):
    handler, base = files
    assert _fetch(f"{base}/download?id=1", tmp_path).name == "download.mp4"


def test_a_web_page_is_not_a_video(files, tmp_path):
    handler, base = files
    handler.html = True
    with pytest.raises(voxa.VideoDownloadError, match="web page"):
        _fetch(f"{base}/keynote.mp4", tmp_path)


def test_a_private_link_says_so(files, tmp_path):
    handler, base = files
    handler.status = 403
    with pytest.raises(voxa.VideoDownloadError, match="isn't public"):
        _fetch(f"{base}/keynote.mp4", tmp_path)
    assert handler.ranges == [None]                             # a refusal isn't retried


def test_a_server_error_is_retried_then_given_up(files, tmp_path):
    handler, base = files
    handler.status = 503
    with pytest.raises(voxa.VideoDownloadError, match="503"):
        _fetch(f"{base}/keynote.mp4", tmp_path)
    assert len(handler.ranges) == voxa.DOWNLOAD_ATTEMPTS
