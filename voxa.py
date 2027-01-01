#!/usr/bin/env python3
"""
Voxa — Professional Video Translation and Dubbing

Pipeline: extract audio -> Whisper transcription -> translate -> TTS -> mux.
Translation: Google, Ollama, or an LLM provider (OpenAI / Anthropic) with
context-aware batch translation. TTS: Edge (online), OpenAI (instructable),
Gemini (online), Piper (offline), or XTTS (voice cloning). Transcription backends: openai-whisper
or faster-whisper.
"""
import argparse
import asyncio
import base64
import contextlib
import functools
import hashlib
import inspect
import io
import json
import logging
import math
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import sysconfig
import threading
import time
import urllib.request
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple


def _detect_version() -> str:
    """Single source of truth for the version: the installed package metadata (built from
    pyproject.toml). Falls back to reading pyproject.toml when running from a source checkout
    (`python voxa.py`) where the distribution isn't installed under its name."""
    try:
        from importlib.metadata import PackageNotFoundError
        from importlib.metadata import version as _pkg_version
        try:
            return _pkg_version("voxa-dub")
        except PackageNotFoundError:
            pass
    except Exception:
        pass
    try:
        pyproject = Path(__file__).with_name("pyproject.toml")
        if pyproject.exists():
            m = re.search(r'^version\s*=\s*"([^"]+)"',
                          pyproject.read_text(encoding="utf-8"), re.M)
            if m:
                return m.group(1)
    except Exception:
        pass
    return "0.0.0+unknown"


__version__ = _detect_version()

# Heavy / third-party dependencies are guarded so the module can still be imported
# (e.g. for unit tests) when they are not installed. They are required to actually
# run the pipeline — this is enforced in main() via _check_runtime_deps().
_MISSING_DEPS: List[str] = []


def _try_import(name, attr=None, optional: bool = False):
    """Import a module (or attribute). Returns it, or None when absent.

    Missing *required* modules are recorded so _check_runtime_deps() can refuse to run.
    Optional ones belong to an extra (e.g. torchaudio, only used by the XTTS path) and
    their absence must not stop a default install from working.
    """
    try:
        mod = __import__(name)
        return getattr(mod, attr) if attr else mod
    except ImportError:
        if not optional:
            _MISSING_DEPS.append(name)
        return None


np = _try_import("numpy")
requests = _try_import("requests")
whisper = _try_import("whisper")
# Only Edge speaks with edge-tts, so a missing or broken one stops an Edge dub (see
# edge_problem), not a dub with another voice. Broken: a package it imports (aiohttp) was
# found with its files half gone, and every dub refused to start over it.
try:
    import edge_tts
    _EDGE_IMPORT_ERROR: Optional[BaseException] = None
except Exception as _edge_error:            # ImportError, or what a damaged file raises
    edge_tts = None
    _EDGE_IMPORT_ERROR = _edge_error
torch = _try_import("torch")                        # pulled in by openai-whisper
torchaudio = _try_import("torchaudio", optional=True)   # only the XTTS path patches it
# Imported separately on purpose: sharing one try block meant a missing noisereduce also
# nulled soundfile, disabling every audio path in the process.
try:
    import soundfile as sf
except ImportError:
    sf = None
    _MISSING_DEPS.append("soundfile")
try:
    import noisereduce as nr
except ImportError:
    nr = None   # source denoising is skipped; the rest of the pipeline still runs
try:
    from deep_translator import GoogleTranslator
except ImportError:
    GoogleTranslator = None
    _MISSING_DEPS.append("deep-translator")
class _NoProgress:
    """Silent stand-in for tqdm: iterates what it wraps and accepts update()/close(), so
    `for x in tqdm(items)`, a manual `pbar = tqdm(total=n)` and `with tqdm(total=n) as bar`
    all keep working without it."""

    def __init__(self, iterable=None, **kwargs):
        self._iterable = iterable if iterable is not None else ()
        self.n = 0

    def __iter__(self):
        return iter(self._iterable)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def update(self, n=1):
        self.n += n

    def close(self):
        pass


try:
    from tqdm import tqdm
except ImportError:
    _MISSING_DEPS.append("tqdm")
    tqdm = _NoProgress

# ─────────────────────────────────────────────
#  OpenAI translation config
# ─────────────────────────────────────────────
# Default models — easily swappable. Override at runtime with --<provider>_model.
DEFAULT_OPENAI_MODEL = "gpt-5.5"   # gpt-5 answers 404, deprecated (checked 2026-12-20)
DEFAULT_ANTHROPIC_MODEL = "claude-opus-4-8"
# OpenRouter is an OpenAI-compatible gateway to many vendors; model names are vendor-prefixed
# (e.g. "openai/gpt-4o-mini", "deepseek/deepseek-chat", "google/gemini-2.0-flash-001").
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENROUTER_MODEL = "openai/gpt-4o-mini"
DEFTROUTER_BASE_URL = "https://api.deftrouter.com/v1"
DEFAULT_DEFTROUTER_MODEL = "openai-gpt-5-4-mini"

# Language map for Ollama
LANG_MAP = {
    'af': 'Afrikaans', 'ar': 'Arabic', 'az': 'Azerbaijani', 'be': 'Belarusian',
    'bg': 'Bulgarian', 'bn': 'Bengali', 'bs': 'Bosnian', 'ca': 'Catalan',
    'cs': 'Czech', 'cy': 'Welsh', 'da': 'Danish', 'de': 'German',
    'el': 'Greek', 'en': 'English', 'eo': 'Esperanto', 'es': 'Spanish',
    'et': 'Estonian', 'eu': 'Basque', 'fa': 'Persian', 'fi': 'Finnish',
    'fr': 'French', 'gl': 'Galician', 'gu': 'Gujarati', 'he': 'Hebrew',
    'hi': 'Hindi', 'hr': 'Croatian', 'hu': 'Hungarian', 'hy': 'Armenian',
    'id': 'Indonesian', 'is': 'Icelandic', 'it': 'Italian', 'ja': 'Japanese',
    'ka': 'Georgian', 'kk': 'Kazakh', 'km': 'Khmer', 'kn': 'Kannada',
    'ko': 'Korean', 'ky': 'Kyrgyz', 'la': 'Latin', 'lo': 'Lao',
    'lt': 'Lithuanian', 'lv': 'Latvian', 'mk': 'Macedonian', 'ml': 'Malayalam',
    'mn': 'Mongolian', 'mr': 'Marathi', 'ms': 'Malay', 'mt': 'Maltese',
    'my': 'Burmese', 'ne': 'Nepali', 'nl': 'Dutch', 'no': 'Norwegian',
    'pa': 'Punjabi', 'pl': 'Polish', 'pt': 'Portuguese', 'ro': 'Romanian',
    'ru': 'Russian', 'si': 'Sinhala', 'sk': 'Slovak', 'sl': 'Slovenian',
    'sq': 'Albanian', 'sr': 'Serbian', 'sv': 'Swedish', 'sw': 'Swahili',
    'ta': 'Tamil', 'te': 'Telugu', 'th': 'Thai', 'tl': 'Tagalog',
    'tr': 'Turkish', 'uk': 'Ukrainian', 'ur': 'Urdu', 'uz': 'Uzbek',
    'vi': 'Vietnamese', 'zh': 'Chinese'
}

# XTTS supported languages
XTTS_SUPPORTED_LANGS = {
    'en', 'es', 'fr', 'de', 'it', 'pt', 'pl', 'tr', 'ru', 'nl',
    'cs', 'ar', 'zh', 'hu', 'ko', 'ja', 'hi'
}

# The --tts engines that copy a voice: from --voice-sample, or from the video's own speech.
CLONING_TTS = ("xtts", "chatterbox", "voxcpm")
# The --tts engines Voxa installs into environments of their own (voxa_engines).
ENGINE_TTS = ("chatterbox", "voxcpm")
# How long VoxCPM2 took per second of speech on a laptop CPU (Ryzen 5 5600H, bf16): 18× to
# 22× in its own voices, 26× to 31× cloning. A GPU is what it is made for.
VOXCPM_CPU_RTF = (18, 31)

# Piper voice per target language: lang → (locale, voice, quality, licence), laid out as in
# rhasspy/piper-voices, which download_piper_model fetches from on first use. Every entry has
# been checked to exist there. The licence is the one the voice's MODEL_CARD gives — that of
# the recordings it was trained on — and is a key of PIPER_LICENCE_USE. Most voices were
# fine-tuned from another one; NOTICE.md lists which. To add a language, pick a voice from
# https://huggingface.co/rhasspy/piper-voices (one that allows commercial use, if the language
# has one), add one line, and add its row to NOTICE.md.
PIPER_VOICES = {
    'ru': ('ru_RU', 'denis', 'medium', 'CC0'),
    'en': ('en_US', 'kristin', 'medium', 'Public domain'),
    'es': ('es_ES', 'davefx', 'medium', 'CC0'),
    'fr': ('fr_FR', 'siwis', 'medium', 'CC BY 4.0'),
    'de': ('de_DE', 'thorsten', 'medium', 'CC0'),
    'it': ('it_IT', 'riccardo', 'x_low', 'M-AILABS'),
    'pt': ('pt_BR', 'edresson', 'low', 'CC BY 4.0'),
    'pl': ('pl_PL', 'darkman', 'medium', 'CC0'),
    'uk': ('uk_UA', 'ukrainian_tts', 'medium', 'CC0'),
    'zh': ('zh_CN', 'huayan', 'x_low', 'Unknown'),
    'ja': ('ja_JP', 'hi_fi_captain', 'medium', 'CC BY-NC-SA 4.0'),
    'ko': ('ko_KR', 'kss', 'medium', 'CC BY-NC-SA 4.0'),
    'nl': ('nl_NL', 'pim', 'medium', 'CC0'),
    'tr': ('tr_TR', 'dfki', 'medium', 'CC BY-NC-SA 4.0'),
    'vi': ('vi_VN', 'vais1000', 'medium', 'CC BY 4.0'),
}

# What each licence in PIPER_VOICES allows commercially: "yes"; "credit" — allowed if the voice
# is credited (CC BY; M-AILABS asks for its notice to be kept); "no"; or "unknown".
PIPER_LICENCE_USE = {
    'CC0': 'yes',
    'Public domain': 'yes',
    'CC BY 4.0': 'credit',
    'M-AILABS': 'credit',
    'CC BY-NC-SA 4.0': 'no',
    'Research only': 'no',
    'Unknown': 'unknown',
}

PIPER_VOICES_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main"

EMOTION_STYLES = ['angry', 'cheerful', 'excited', 'friendly', 'hopeful', 'sad',
                  'shouting', 'terrified', 'unfriendly', 'whispering']


def forced_load(uri, frame_offset: int = 0, num_frames: int = -1, normalize: bool = True,
                channels_first: bool = True, **kwargs):
    """torchaudio.load, read with soundfile: torchaudio's own backends differ from one version
    to the next, and XTTS reads its reference clip with it. Reads only the frames asked for,
    from frame_offset, num_frames of them (-1: to the end), as pyannote reads a window of a
    file: given the whole file instead, its diarization fails on any video longer than a
    window ("Sizes of tensors must match"). Always float32, (channels, frames) unless
    channels_first is False; other arguments (the backend) are ignored."""
    stop = None if num_frames is None or num_frames < 0 else frame_offset + num_frames
    data, samplerate = sf.read(uri, dtype='float32', start=frame_offset or 0, stop=stop,
                               always_2d=True)
    tensor = torch.from_numpy(data)                     # (frames, channels)
    if channels_first:
        tensor = tensor.transpose(0, 1)
    return tensor.contiguous(), samplerate


def _apply_runtime_patches():
    """Apply library patches needed at runtime (safe no-op when deps are absent)."""
    if torchaudio is not None:
        torchaudio.load = forced_load
    os.environ["COQUI_TOS_AGREED"] = "1"


@contextlib.contextmanager
def _allow_unsafe_torch_load():
    """Temporarily allow full (weights_only=False) torch.load for TRUSTED local model
    checkpoints (XTTS / Whisper) that store non-tensor objects, then restore the safe
    default. This replaces the former process-wide patch, which left arbitrary-pickle
    deserialization enabled for every torch.load in the process."""
    if torch is None:
        yield
        return
    original = torch.load
    torch.load = functools.partial(torch.load, weights_only=False)
    try:
        yield
    finally:
        torch.load = original


# Library-level logging goes to this named logger. Voxa never configures the root
# logger, so importing it (or embedding it in another app) leaves that app's
# logging configuration untouched.
_LOG = logging.getLogger("voxa")


def _check_runtime_deps() -> bool:
    """Return True if all runtime dependencies are importable, else print guidance."""
    if _MISSING_DEPS:
        print("❌ Missing required packages: " + ", ".join(_MISSING_DEPS) +
              "\n   Run `voxa doctor` for the command that installs them.")
        return False
    return True


FFMPEG_INSTALL_HINT = (
    "   Install FFmpeg and make sure it is on your PATH:\n"
    "     Ubuntu/Debian : sudo apt install ffmpeg\n"
    "     Fedora/RHEL   : sudo dnf install ffmpeg\n"
    "     macOS         : brew install ffmpeg\n"
    "     Windows       : winget install Gyan.FFmpeg"
)


def _check_external_tools() -> bool:
    """Verify the external binaries the pipeline shells out to. Checked before any work
    so a missing FFmpeg fails with an actionable message instead of an exit-code dump."""
    if shutil.which("ffmpeg") is None:
        print("❌ FFmpeg not found.\n" + FFMPEG_INSTALL_HINT +
              "\n   `voxa doctor` checks the rest of the install too.")
        return False
    return True


def _looks_like_url(s: str) -> bool:
    """True for a link input: http(s), or s3:// for a public S3 object. It is downloaded to a
    local file before the run (directly, or with yt-dlp for a site like YouTube)."""
    return s.startswith(("http://", "https://", "s3://"))


def _check_input_videos(videos: List[str]) -> bool:
    """Verify every input path exists, is a file and is non-empty, before creating a
    workspace or loading any model. URL inputs are skipped — they are validated when
    downloaded (or reported by --dry-run)."""
    ok = True
    for v in videos:
        if _looks_like_url(v):
            continue
        p = Path(v)
        if not p.exists():
            print(f"❌ Input video not found: {v}")
            ok = False
        elif not p.is_file():
            print(f"❌ Input path is not a file: {v}")
            ok = False
        elif p.stat().st_size == 0:
            print(f"❌ Input video is empty: {v}")
            ok = False
    return ok


class FFmpegError(RuntimeError):
    """An ffmpeg invocation failed. Carries the tail of ffmpeg's own stderr, which is
    almost always the only useful part of the diagnosis."""


class TTSError(Exception):
    """Raised by a TTS adapter when speech synthesis cannot proceed."""


class VideoDownloadError(RuntimeError):
    """A URL input could not be fetched (yt-dlp missing, network, or unavailable video)."""


_YTDLP_HINT = ("A link to a site like YouTube needs yt-dlp — install it with:  "
               "pip install 'voxa-dub[url]'. A file's own link (a direct .mp4, Google Drive, "
               "S3) works without it.")


def _ytdlp_available() -> bool:
    try:
        import yt_dlp  # noqa: F401
        return True
    except Exception:
        return False


def download_video(url: str, dest_dir: Path) -> Path:
    """Download one video URL to `dest_dir` with yt-dlp and return the local mp4 path.

    Optional feature: yt-dlp is an extra, not a core dependency. **Downloading may breach the
    source platform's Terms of Service — the caller is responsible for having the right to the
    content** (the CLI prints this before it runs). An already-downloaded file is reused, so a
    re-run resumes instead of fetching again."""
    try:
        import yt_dlp
    except Exception as e:
        raise VideoDownloadError(_YTDLP_HINT) from e
    opts = {
        "outtmpl": str(dest_dir / "%(title).80s [%(id)s].%(ext)s"),
        "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "overwrites": False,        # reuse a prior download (resume-friendly)
        "quiet": True, "no_warnings": True, "noprogress": True,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            path = Path(ydl.prepare_filename(info))
            if not path.exists():           # after a merge the real file is the .mp4
                path = path.with_suffix(".mp4")
    except VideoDownloadError:
        raise
    except Exception as e:
        raise VideoDownloadError(f"failed to download {url}: {e}") from e
    if not path.exists() or path.stat().st_size == 0:
        raise VideoDownloadError(f"download produced no usable file for {url}")
    return path


# --------------------------------------------------------------------------- #
# A file's own link: fetched directly, without yt-dlp, and resumed where it stopped
# --------------------------------------------------------------------------- #

MEDIA_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi")
_MEDIA_TYPES = {"video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm",
                "video/x-matroska": ".mkv", "video/x-msvideo": ".avi", "video/x-m4v": ".m4v"}
_DRIVE_ID = re.compile(r"/file/d/([\w-]{10,})|[?&]id=([\w-]{10,})")
DOWNLOAD_ATTEMPTS = 5


def drive_download_url(url: str) -> Optional[str]:
    """A Google Drive file link (…/file/d/<id>/view, open?id=, uc?id=) as the link that gives
    the file itself, past the page Drive shows for files too big to scan. None if `url` isn't
    a Drive file. Only a file shared as "Anyone with the link" comes back as a video."""
    from urllib.parse import urlsplit
    parts = urlsplit(url)
    if parts.hostname not in ("drive.google.com", "docs.google.com",
                              "drive.usercontent.google.com"):
        return None
    found = _DRIVE_ID.search(parts.path + ("?" + parts.query if parts.query else ""))
    if not found:
        return None
    file_id = found.group(1) or found.group(2)
    return (f"https://drive.usercontent.google.com/download?id={file_id}"
            f"&export=download&confirm=t")


def s3_https_url(url: str) -> str:
    """s3://bucket/key as its public HTTPS address. A bucket with dots in its name is put in
    the path: its own host name wouldn't match S3's certificate."""
    from urllib.parse import quote
    bucket, _, key = url[len("s3://"):].partition("/")
    if not bucket or not key:
        raise VideoDownloadError(f"{url}: an S3 link is s3://bucket/path/to/video.mp4")
    key = quote(key, safe="/~-._")
    if "." in bucket:
        return f"https://s3.amazonaws.com/{bucket}/{key}"
    return f"https://{bucket}.s3.amazonaws.com/{key}"


def direct_source(url: str) -> Optional[str]:
    """The address to fetch a link's file from, when the link is a file's own rather than a
    page a site plays it on: s3://, a Drive file, an S3 or a signed cloud-storage link, or a
    link whose path ends in a video's extension. None means a site, for yt-dlp."""
    from urllib.parse import parse_qs, urlsplit
    if url.startswith("s3://"):
        return s3_https_url(url)
    drive = drive_download_url(url)
    if drive:
        return drive
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    query = {k.lower() for k in parse_qs(parts.query)}
    if host == "amazonaws.com" or host.endswith(".amazonaws.com"):
        return url
    if query & {"x-amz-signature", "x-goog-signature"} or {"sv", "sig"} <= query:
        return url                                  # signed S3, Google Cloud, Azure links
    if parts.path.lower().endswith(MEDIA_EXTS):
        return url
    return None


def _download_name(url: str, headers) -> str:
    """The file's name: what the server calls it (Content-Disposition), else the link's last
    path part, given a video's extension if it has none."""
    from urllib.parse import unquote, urlsplit
    name = ""
    disposition = headers.get("Content-Disposition") or ""
    star = re.search(r"filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)", disposition)
    plain = re.search(r'filename\s*=\s*"?([^";]+)"?', disposition)
    if star:
        name = unquote(star.group(1).strip())
    elif plain:
        name = plain.group(1).strip()
    if not name:
        name = unquote(PurePosixPath(urlsplit(url).path).name)
    name = re.sub(r"[^\w.\- ()\[\]]+", "_", Path(name).name).strip("._ ") or "video"
    if not name.lower().endswith(MEDIA_EXTS):
        kind = (headers.get("Content-Type") or "").split(";")[0].strip().lower()
        name += _MEDIA_TYPES.get(kind, ".mp4")
    return name[:150]


def _http_problem(url: str, status: int) -> str:
    if status in (401, 403):
        return (f"{url} refused the download ({status}): the link isn't public. Share it as "
                f"\"Anyone with the link\", or use a presigned link")
    if status == 404:
        return f"{url} has no file there (404)"
    return f"{url} answered {status}"


def fetch_direct(url: str, dest_dir: Path, *, attempts: int = DOWNLOAD_ATTEMPTS,
                 log: Callable[[str], None] = print, sleep: Callable[[float], None] = time.sleep
                 ) -> Path:
    """Download a file's own link to `dest_dir` and return its path. The bytes go to a .part
    file named by the link, so a dropped connection, and a later run, go on from where it
    stopped (HTTP Range); a file fetched before is reused. A web page in place of a file (a
    Drive file that isn't shared, a sign-in) is an error, not a video."""
    import urllib.error
    source = direct_source(url) or url
    key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    part = dest_dir / f".voxa-download-{key}.part"
    done = dest_dir / f".voxa-download-{key}.json"
    try:
        rec = json.loads(done.read_text(encoding="utf-8"))
        kept = dest_dir / rec["name"]
        if kept.is_file() and kept.stat().st_size == rec["size"]:
            return kept
    except (OSError, ValueError, KeyError, TypeError):
        pass
    dest_dir.mkdir(parents=True, exist_ok=True)
    total: Optional[int] = None
    name: Optional[str] = None
    shown = time.monotonic()
    failures = 0
    while True:
        have = part.stat().st_size if part.exists() else 0
        headers = {"User-Agent": f"Voxa/{__version__}", "Accept": "*/*"}
        if have:
            headers["Range"] = f"bytes={have}-"
        try:
            with urllib.request.urlopen(urllib.request.Request(source, headers=headers),
                                        timeout=60) as resp:
                kind = (resp.headers.get("Content-Type") or "").lower()
                if kind.startswith(("text/html", "application/xhtml")):
                    raise VideoDownloadError(
                        f"{url} gave a web page, not a video: the link isn't a file's own, or "
                        f"isn't public (on Drive: Share → Anyone with the link)")
                name = name or _download_name(source, resp.headers)
                status = resp.status
                if have and status != 206:          # the server ignored Range: start over
                    have = 0
                length = resp.headers.get("Content-Length")
                ranged = resp.headers.get("Content-Range") or ""
                if "/" in ranged and ranged.rsplit("/", 1)[1].isdigit():
                    total = int(ranged.rsplit("/", 1)[1])
                elif length and length.isdigit():
                    total = have + int(length)
                with part.open("ab" if have else "wb") as out:
                    while piece := resp.read(1 << 20):
                        out.write(piece)
                        have += len(piece)
                        failures = 0
                        if total and time.monotonic() - shown > 15:
                            shown = time.monotonic()
                            log(f"   {have / total:.0%} of {total / (1 << 20):,.0f} MB")
            if total is not None and have < total:
                raise ConnectionError(f"the connection closed at {have} of {total} bytes")
            break
        except urllib.error.HTTPError as e:
            if e.code == 416 and have:              # what we have is already all of it
                if total is None or have >= total:
                    break
                part.unlink(missing_ok=True)
                continue
            if e.code in (408, 429) or e.code >= 500:
                failures += 1
                if failures >= attempts:
                    raise VideoDownloadError(_http_problem(url, e.code)) from e
            else:
                raise VideoDownloadError(_http_problem(url, e.code)) from e
        except VideoDownloadError:
            raise
        except (urllib.error.URLError, OSError, ConnectionError) as e:
            failures += 1
            if failures >= attempts:
                raise VideoDownloadError(
                    f"couldn't download {url} ({e}); run again to go on from where it "
                    f"stopped") from e
        delay = min(30.0, 2.0 ** failures)
        log(f"   ↻ the download stopped; going on in {delay:.0f} s ({failures}/{attempts})")
        sleep(delay)
    if not part.exists() or part.stat().st_size == 0:
        raise VideoDownloadError(f"{url} gave an empty file")
    dest = dest_dir / (name or "video.mp4")
    os.replace(part, dest)
    done.write_text(json.dumps({"name": dest.name, "size": dest.stat().st_size}),
                    encoding="utf-8")
    return dest


def _resolve_video_inputs(videos: List[str], dest_dir: Path, logger=None) -> List[str]:
    """Return a list of local file paths: a file's own link (direct, Drive, S3) is downloaded
    directly, any other link via yt-dlp (with a Terms-of-Service notice), a local path is
    passed through unchanged."""
    log = (logger.info if logger else print)
    resolved: List[str] = []
    for v in videos:
        if not _looks_like_url(v):
            resolved.append(v)
            continue
        if direct_source(v):
            log(f"🌐 Downloading {v}")
            log("   ⚠️  You are responsible for having the right to this content.")
            path = fetch_direct(v, dest_dir, log=log)
        else:
            log(f"🌐 Downloading from {v} via yt-dlp")
            log("   ⚠️  You are responsible for having the right to this content; downloading "
                "may breach the source platform's Terms of Service.")
            path = download_video(v, dest_dir)
        log(f"   ✓ Saved: {path.name}")
        resolved.append(str(path))
    return resolved


def run_ffmpeg(cmd: List[str], what: str, *, stderr_lines: int = 5,
               cwd: Optional[Path] = None) -> None:
    """Run ffmpeg, and on failure raise FFmpegError quoting what ffmpeg actually said.
    The bare `check=True` this replaces discarded stderr, leaving users with nothing but
    a numeric exit status. `-hide_banner` keeps the build blurb out of the diagnosis and
    `-nostdin` stops ffmpeg from swallowing the terminal's input."""
    if cmd and cmd[0] == "ffmpeg":
        cmd = [cmd[0], "-hide_banner", "-nostdin", *cmd[1:]]
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                          encoding="utf-8", errors="replace", cwd=cwd)
    if proc.returncode != 0:
        tail = [ln for ln in (proc.stderr or "").strip().splitlines() if ln.strip()]
        detail = "\n".join(f"   {ln}" for ln in tail[-stderr_lines:]) or "   (no stderr output)"
        raise FFmpegError(f"{what} failed (ffmpeg exit {proc.returncode}):\n{detail}")


def load_dotenv(path: str = ".env") -> int:
    """Minimal, zero-dependency .env loader. Sets os.environ for each `KEY=VALUE`
    line whose key isn't already set (existing env vars win). Returns the count loaded."""
    p = Path(path)
    if not p.exists():
        return 0
    loaded = 0
    try:
        for raw in p.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            if key.startswith("export "):
                key = key[len("export "):].strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
                loaded += 1
    except Exception as e:
        _LOG.warning(f"Failed to read {path}: {e}")
    return loaded


def load_config_defaults(path: str) -> Dict:
    """Load a JSON config file of default option values (argparse dest names, e.g.
    {"translator": "openai", "target_lang": "ru"}). Returns {} on missing/invalid."""
    p = Path(path)
    if not p.exists():
        _LOG.warning(f"Config file not found: {path}")
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as e:
        _LOG.warning(f"Failed to parse config {path}: {e}")
        return {}


def _has_content(path: Path, min_bytes: int = 1) -> bool:
    """True if the file exists and is at least min_bytes. Treats a stale 0-byte
    artifact (e.g. left by a failed run) as absent so it gets regenerated."""
    try:
        return path.exists() and path.stat().st_size >= min_bytes
    except OSError:
        return False


_TTS_WS_RE = re.compile(r"\s+")


def normalize_tts_text(text: str) -> str:
    """Light, engine-agnostic cleanup before synthesis: flatten newlines, collapse
    whitespace, fold typographic quotes/dashes/ellipsis to speakable equivalents, and
    guarantee terminal punctuation. XTTS in particular drags or hallucinates on text
    with no sentence end, so this measurably stabilizes delivery."""
    if not text:
        return ""
    t = text.replace("\n", " ").replace("\r", " ")
    for a, b in (("“", '"'), ("”", '"'), ("‘", "'"), ("’", "'"),
                 ("—", ", "), ("–", ", "), ("…", ".")):
        t = t.replace(a, b)
    t = _TTS_WS_RE.sub(" ", t).strip()
    if not t:
        return ""
    if t[-1] not in ".!?,:;":
        t += "."
    return t


def split_for_tts(text: str, max_chars: int = 220) -> List[str]:
    """Split text into synthesis chunks no longer than ~max_chars, preferring sentence
    then clause boundaries. Keeps XTTS-class models out of their long-input failure mode
    (slowdown / vowel drag / truncation on long, unpunctuated inputs)."""
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]
    chunks, cur = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        parts = re.split(r"(?<=[,;:])\s+", sentence) if len(sentence) > max_chars else [sentence]
        for p in parts:
            if not p:
                continue
            if cur and len(cur) + 1 + len(p) > max_chars:
                chunks.append(cur.strip())
                cur = p
            else:
                cur = (cur + " " + p).strip() if cur else p
    if cur.strip():
        chunks.append(cur.strip())
    # Hard-wrap any chunk with no punctuation to break on.
    out: List[str] = []
    for c in chunks:
        while len(c) > max_chars:
            cut = c.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars
            out.append(c[:cut].strip())
            c = c[cut:].strip()
        if c:
            out.append(c)
    return out


# ─────────────────────────────────────────────
#  XTTS v2 — voice cloning
# ─────────────────────────────────────────────

# ─────────────────────────────────────────────
#  Where the models run
# ─────────────────────────────────────────────
DEVICES = ("auto", "cpu", "cuda", "mps")


def mps_usable() -> bool:
    """Whether Apple's GPU can take work: torch says it's there and a tensor can be put on it.
    Asking is_available() alone isn't enough: GitHub's macOS runners report one that can't
    allocate two numbers."""
    if torch is None:
        return False
    try:
        if not torch.backends.mps.is_available():
            return False
        torch.zeros(2, device="mps")
        return True
    except Exception:
        return False


def pick_device(choice: Optional[str] = "auto") -> str:
    """The device for --device: "auto" is CUDA when there is a GPU it can use, else the CPU;
    Apple's GPU only when asked for ("mps"), as that is experimental. A device that isn't
    there falls back to the CPU, with a warning."""
    if torch is None or choice == "cpu":
        return "cpu"
    if choice == "mps":
        if mps_usable():
            return "mps"
        _LOG.warning("⚠️  --device mps: Apple's GPU isn't usable here; running on the CPU")
        return "cpu"
    if choice == "cuda" and not torch.cuda.is_available():
        _LOG.warning("⚠️  --device cuda: no CUDA GPU here; running on the CPU")
        return "cpu"
    return "cuda" if torch.cuda.is_available() else "cpu"


def load_xtts_model(device: str = "auto"):
    """Load XTTS v2 model (downloaded automatically on first run). On CUDA when there is one
    and `device` allows it, else the CPU: Coqui's XTTS isn't known to run on Apple's GPU."""
    try:
        from TTS.api import TTS
        _LOG.info("🔄 Loading XTTS v2 model (first run may take a while)...")
        device = "cpu" if device in ("cpu", "mps") or not torch.cuda.is_available() else "cuda"
        # XTTS checkpoints store config objects, so they need weights_only=False —
        # scoped to this trusted local load only (see _allow_unsafe_torch_load).
        with _allow_unsafe_torch_load():
            tts = TTS("tts_models/multilingual/multi-dataset/xtts_v2").to(device)
        _LOG.info(f"✓ XTTS v2 loaded on {device.upper()}")
        return tts
    except ImportError:
        _LOG.error("❌ Coqui TTS not found. Install with: pip install 'voxa-dub[xtts]'")
        return None
    except Exception as e:
        _LOG.error(f"❌ Failed to load XTTS model: {e}")
        return None


def _voice_sample_filter() -> str:
    """ffmpeg filter chain for cloning-reference hygiene: high-pass out rumble/hum,
    trim silences to maximize speech content, and loudness-normalize for a consistent
    conditioning signal."""
    return ("highpass=f=80,"
            "silenceremove=start_periods=1:start_silence=0.1:start_threshold=-38dB:"
            "stop_periods=-1:stop_silence=0.35:stop_threshold=-38dB,"
            "loudnorm=I=-20:TP=-2:LRA=11")


def extract_voice_sample(video_path: str, output_wav: str,
                         duration: float = 18.0, skip_start: float = 1.0) -> bool:
    """Extract a *cleaned* reference clip for voice cloning. A clean, consistent
    reference is the single biggest lever on cloned-voice quality — a raw blind grab
    of the first N seconds (music, room tone, second speakers, wildly varying level)
    is the main cause of 'heavy / deep / unstable' cloned timbre. Skips a short intro,
    high-passes, trims silence, and loudness-normalizes; falls back to a plain grab if
    cleaning leaves too little audio."""
    try:
        subprocess.run([
            "ffmpeg", "-y", "-ss", str(skip_start), "-i", video_path,
            "-vn", "-af", _voice_sample_filter(),
            "-ar", "22050", "-ac", "1", "-t", str(duration), output_wav
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        try:
            cleaned_dur = sf.info(output_wav).duration
        except Exception:
            cleaned_dur = None
        if cleaned_dur is not None and cleaned_dur < 3.0:
            _LOG.warning("Cleaned reference < 3s; falling back to a plain 30s extraction")
            subprocess.run([
                "ffmpeg", "-y", "-i", video_path, "-vn", "-acodec", "pcm_s16le",
                "-ar", "22050", "-ac", "1", "-t", "30", output_wav
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        _LOG.info(f"✓ Extracted cleaned voice sample: {output_wav}")
        return True
    except Exception as e:
        _LOG.error(f"❌ Failed to extract voice sample: {e}")
        return False


def _extract_reference_window(video_path: str, out_wav: str, start: float, dur: float) -> bool:
    """Cut a cleaned mono reference clip [start, start+dur] from the source for voice cloning."""
    try:
        subprocess.run(["ffmpeg", "-y", "-ss", str(max(0.0, start)), "-i", video_path, "-vn",
                        "-af", _voice_sample_filter(), "-ar", "22050", "-ac", "1",
                        "-t", str(max(1.0, dur)), out_wav],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return sf.info(out_wav).duration >= 1.0
    except Exception:
        return False


def _extract_speaker_samples(video_path: str, subs, work_dir: Path) -> Dict[str, str]:
    """For --diarize with XTTS: one cloning reference per speaker, cut from the source where that
    speaker actually talks (its longest turn, capped so it stays that one speaker). Each dubbed
    speaker then keeps the *original* speaker's voice. Returns {speaker: wav_path}; a speaker whose
    extraction fails is simply left to the default reference."""
    best: Dict[str, Tuple[float, float]] = {}   # speaker -> (start_s, dur_s) of its longest turn
    for s in subs:
        spk = getattr(s, "speaker", None)
        if not spk:
            continue
        start = _sub_start_ms(s) / 1000.0
        dur = (_sub_end_ms(s) - _sub_start_ms(s)) / 1000.0
        if spk not in best or dur > best[spk][1]:
            best[spk] = (start, dur)
    refs: Dict[str, str] = {}
    for spk, (start, dur) in best.items():
        out = work_dir / f"xtts_ref_{re.sub(r'[^A-Za-z0-9_]', '_', spk)}.wav"
        if _extract_reference_window(video_path, str(out), start, min(dur, 15.0)):
            refs[spk] = str(out)
    return refs


def _xtts_call(tts_model, text: str, speaker_wav: str, lang: str, out_path: str):
    """One XTTS synthesis call with stability-tuned parameters, falling back to plain
    defaults if the installed Coqui version doesn't accept the kwargs. Lower temperature
    + repetition penalty reduce the run-to-run variance and vowel drag; we disable the
    model's internal splitting because we chunk the text ourselves (split_for_tts)."""
    try:
        tts_model.tts_to_file(text=text, speaker_wav=speaker_wav, language=lang,
                              file_path=out_path, split_sentences=False,
                              temperature=0.5, repetition_penalty=2.0, length_penalty=1.0)
    except TypeError:
        tts_model.tts_to_file(text=text, speaker_wav=speaker_wav, language=lang,
                              file_path=out_path)


def _xtts_synthesize_segment(tts_model, text: str, speaker_wav: str, lang: str,
                             out_file: Path, work_dir: Path, tag, sample_rate: int) -> bool:
    """Synthesize one subtitle line: normalize, split into safe-length chunks, synthesize
    each, and concatenate into `out_file`. Returns True on non-empty output."""
    chunks = split_for_tts(normalize_tts_text(text))
    if not chunks:
        return False
    pieces = []
    for ci, chunk in enumerate(chunks):
        cf = work_dir / f"xtts_raw_{tag}_{ci}.wav"
        try:
            _xtts_call(tts_model, chunk, speaker_wav, lang, str(cf))
        except Exception as e:
            _LOG.error(f"XTTS chunk {tag}.{ci} error: {e}")
            continue
        if _has_content(cf, 1000):
            try:
                data, _ = sf.read(str(cf), dtype="float32")
                pieces.append(data)
            except Exception as e:
                _LOG.warning(f"XTTS chunk {tag}.{ci} read failed: {e}")
    if not pieces:
        return False
    joined = pieces[0] if len(pieces) == 1 else np.concatenate(pieces)
    sf.write(str(out_file), joined, sample_rate, subtype="PCM_16")
    return _has_content(out_file, 1000)


XTTS_REGEN_ATTEMPTS = 2   # A3: max quality-gate re-synthesis attempts per flagged XTTS segment


def _safe_unlink(*paths) -> None:
    """Delete paths if present, ignoring missing-file / OS errors (temp cleanup)."""
    for p in paths:
        try:
            Path(p).unlink()
        except OSError:
            pass


def _score_better(cand: Dict, best: Dict) -> bool:
    """True if speech score `cand` beats `best`: prefer passing the gate, then fewer failed
    checks, then lower WER. Used by A3 to keep the best of several stochastic XTTS takes."""
    if bool(cand.get("ok")) != bool(best.get("ok")):
        return bool(cand.get("ok"))
    cr, br = len(cand.get("reasons", [])), len(best.get("reasons", []))
    if cr != br:
        return cr < br
    return cand.get("wer", 1.0) < best.get("wer", 1.0)


def _xtts_fit_candidate(tts_model, text: str, speaker_wav: str, xtts_lang: str,
                        raw_path: Path, fin_path: Path, work_dir: Path, tag,
                        sample_rate: int, target_duration: float,
                        enable_stretch: bool) -> bool:
    """Synthesize one XTTS candidate and prepare it into fin_path (A3 regeneration), as the
    first take is; returns True on non-empty output."""
    if not _xtts_synthesize_segment(tts_model, text, speaker_wav, xtts_lang,
                                    raw_path, work_dir, tag, sample_rate):
        return False
    return _prepare_clip(raw_path, fin_path, sample_rate) and _has_content(fin_path, 1000)


async def generate_xtts(subs, tts_model, speaker_wav: str, lang_code: str,
                        concat_list: list, temp_files: list,
                        work_dir: Path, enable_stretch: bool,
                        quality_gate: bool = False, asr_model=None,
                        media_ms: Optional[float] = None,
                        speaker_refs: Optional[Dict[str, str]] = None):
    """Cloned speech with XTTS v2. Timeline, placement and scoring come from
    synthesize_timeline; A3 quality-gate regeneration runs in the on_ready hook. With
    speaker_refs (from --diarize), each segment clones its own speaker's reference."""
    sample_rate = 24000
    xtts_lang = lang_code[:2].lower()
    if xtts_lang not in XTTS_SUPPORTED_LANGS:
        _LOG.warning(f"⚠️  XTTS may not support '{xtts_lang}', attempting anyway")
    if not Path(speaker_wav).exists():
        _LOG.error(f"❌ Speaker WAV not found: {speaker_wav}")
        return

    _LOG.info(f"🎙️  XTTS voice cloning from: {speaker_wav}")
    _LOG.info(f"🌍 Target language: {xtts_lang}")

    def _ref_for(i: int) -> str:
        # Per-speaker reference under --diarize, else the one shared reference.
        if speaker_refs:
            return speaker_refs.get(getattr(subs[i], "speaker", None), speaker_wav)
        return speaker_wav

    def _render(i, text, final_file, target_duration):
        raw_file = work_dir / f"xtts_raw_{i}.wav"
        if not _xtts_synthesize_segment(tts_model, text, _ref_for(i), xtts_lang,
                                        raw_file, work_dir, i, sample_rate):
            _LOG.warning(f"XTTS produced empty output for segment {i}: {text[:40]}")
            return False
        temp_files.append(str(raw_file))
        return _prepare_clip(raw_file, final_file, sample_rate)

    def _regenerate(i, text, final_file, target_duration):
        """A3: XTTS sampling is stochastic, so a flagged take can be improved by re-rolling.
        Scored BEFORE placement, because placement trims over-runs and that would skew the
        ASR round-trip. Only active with --quality-gate (it needs the gate ASR model)."""
        if not (quality_gate and asr_model is not None and _has_content(final_file, 1000)):
            return None
        best = score_speech(str(final_file), text, asr_model=asr_model, lang=xtts_lang)
        attempt = 0
        while not best["ok"] and attempt < XTTS_REGEN_ATTEMPTS:
            attempt += 1
            cand_raw = work_dir / f"xtts_rawcand_{i}_{attempt}.wav"
            cand_fin = work_dir / f"xtts_fincand_{i}_{attempt}.wav"
            if not _xtts_fit_candidate(tts_model, text, _ref_for(i), xtts_lang,
                                       cand_raw, cand_fin, work_dir, f"{i}c{attempt}",
                                       sample_rate, target_duration, enable_stretch):
                _safe_unlink(cand_raw, cand_fin)
                continue
            cand = score_speech(str(cand_fin), text, asr_model=asr_model, lang=xtts_lang)
            if _score_better(cand, best):
                shutil.copyfile(str(cand_fin), str(final_file))
                best = cand
            _safe_unlink(cand_raw, cand_fin)
        if attempt:
            _LOG.info(f"♻️  segment {i}: regenerated {attempt}x → "
                         f"{'ok' if best['ok'] else 'best-effort'} "
                         f"(wer {best.get('wer', 'n/a')})")
        return best

    await synthesize_timeline(
        subs, engine="xtts", prefix="xtts", sample_rate=sample_rate, work_dir=work_dir,
        concat_list=concat_list, temp_files=temp_files, render=_render, on_ready=_regenerate,
        text_of=lambda s: s.text.strip(), desc="XTTS Synthesis", unit="phrase",
        quality_gate=quality_gate, asr_model=asr_model, gate_lang=xtts_lang,
        media_ms=media_ms, enable_stretch=enable_stretch, check_run_on=True)
def infer_delivery(text: str) -> str:
    """Language-agnostic delivery hint from a line's punctuation/structure (questions,
    exclamations, trailing-off), appended to the TTS instruction. A cheap structural tier;
    LLM-tagged per-line emotion is the planned upgrade (A2 T1)."""
    t = (text or "").strip()
    if not t:
        return ""
    if t.endswith("?") or t.endswith(("?\"", "?»", "?'")):
        return "Deliver this line as a genuine question, with natural rising intonation."
    if t.endswith("!") or (len(t) > 8 and t.isupper()):
        return "Deliver this line with lively, energetic emphasis."
    if t.endswith(("...", "…")):
        return "Let this line trail off softly and thoughtfully."
    return ""


# A2 T1: cheap text model used only to infer per-line delivery directions.
DEFAULT_DELIVERY_MODEL = "gpt-4o-mini"


def _parse_delivery_json(raw: str, expected: int) -> List[str]:
    """Parse a {"deliveries": [...]} response into exactly `expected` strings. Returns a
    list of '' (neutral) on any parse/shape/count failure — never raises."""
    if not raw:
        return [""] * expected
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\s*", "", s).rstrip("`").strip()
    try:
        data = json.loads(s)
    except Exception:
        return [""] * expected
    if isinstance(data, dict):
        arr = data.get("deliveries")
    elif isinstance(data, list):
        arr = data
    else:
        arr = None
    if not isinstance(arr, list) or len(arr) != expected:
        return [""] * expected
    return [str(x).strip().strip('"').strip() for x in arr]


def _delivery_hint(index: int, deliveries: List[str], raw_text: str) -> str:
    """Delivery direction for one line: the LLM tag (A2 T1) when present, else the
    structural hint (T0). Inferred from the RAW subtitle line, never the TTS-normalized
    one — normalization folds '…' to '.', which would silently hide the trailing-off hint."""
    if 0 <= index < len(deliveries) and deliveries[index]:
        return deliveries[index]
    return infer_delivery(raw_text)


def infer_delivery_llm(texts: List[str], client, *,
                       model: str = DEFAULT_DELIVERY_MODEL) -> List[str]:
    """A2 T1: one batched LLM pass that tags each line with a SHORT delivery direction
    (emotion / energy / pace / tone) for expressive TTS — richer than the structural
    infer_delivery() heuristic. Returns a list aligned to `texts`; entries are '' where
    neutral or on any failure, so the caller cleanly falls back to the heuristic.
    Best-effort and self-contained: never raises, one API call for the whole job."""
    n = len(texts)
    if n == 0 or client is None:
        return [""] * n
    numbered = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(texts))
    system = (
        "You are a voice-acting director for a text-to-speech engine. For each numbered "
        "line, write a SHORT delivery direction (at most 10 words) describing the emotion, "
        "energy, pace and tone for reading THAT line aloud — e.g. 'warm and reassuring, "
        "unhurried' or 'urgent, tense, clipped'. Do NOT repeat, quote or translate the "
        "line. If a line is plain and neutral, return an empty string for it. Return ONLY "
        'JSON: {"deliveries": [...]} with exactly ' + str(n) + " items, in the given order."
    )
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": numbered}],
            response_format={"type": "json_object"},
        )
        raw = resp.choices[0].message.content
    except Exception as e:
        _LOG.debug(f"delivery LLM failed ({e}); falling back to structural hints")
        return [""] * n
    return _parse_delivery_json(raw, n)


# ── Speech style: operator layer + LOCKED timing guard ──
#
# Emotion must change HOW a line sounds, never how long it takes. The guard below is
# appended to every request and always comes last, so the model weights it most: an
# expressive style can't turn into slow, pause-heavy delivery that placement would then
# have to play faster (see _plan_line). It is exactly the historical default
# instruction, so with no operator style the request is unchanged.
DEFAULT_TTS_TIMING_GUARD = (
    "Speak naturally and clearly at a steady, even pace that matches the natural rhythm "
    "of speech. Do not slow down or add pauses."
)

# Style phrases that fight the guard by asking for slower / pause-heavy delivery.
_PACING_CONFLICT_RE = re.compile(
    r"\b(slow|slowly|slower|pause|pauses|linger|lingering|drawn[- ]out|leisurely|"
    r"unhurried|drag it out|drag out|take your time)\b",
    re.IGNORECASE,
)


def _as_sentence(part: str) -> str:
    """Terminate a fragment so composed instructions read as separate sentences instead of
    running together (the guard has to land as its own clear directive)."""
    p = (part or "").strip()
    return (p if p[-1] in ".!?" else p + ".") if p else ""


def _build_tts_instructions(style: str = "", hint: str = "",
                            guard: str = DEFAULT_TTS_TIMING_GUARD) -> str:
    """Compose one line's TTS `instructions`: operator style, then the per-line delivery
    hint, then the locked timing guard LAST. With no style and no hint this is exactly the
    guard — i.e. byte-identical to the previous default instruction."""
    parts = (_as_sentence(style), _as_sentence(hint), (guard or "").strip())
    return " ".join(p for p in parts if p).strip()


def _detect_pacing_conflicts(style: str) -> List[str]:
    """Phrases in an operator style that ask for slower or pause-heavy delivery. The guard
    still wins; surfacing these explains why such a style won't fully take effect."""
    return sorted({m.group(0).lower() for m in _PACING_CONFLICT_RE.finditer(style or "")})


# Self-hosted speech servers (by base URL) that rejected the `language` field: it is not sent
# to them again, so a strict server costs one extra request per run, not one per line.
_TTS_LANGUAGE_REJECTED: set = set()
# Self-hosted servers that refused a request for want of a key, told so once (see below).
_TTS_KEY_HINTED: set = set()


def _openai_speech_create(client, kwargs, max_retries: int = 5):
    """OpenAI TTS speech.create with exponential backoff on rate-limit / 5xx errors, so
    parallel synthesis (--tts-workers > 1) rides out a 429 instead of dropping the segment.
    Retries without the `instructions` param on an older SDK that rejects it (TypeError).
    A self-hosted server that answers 400/422 to the `language` field (sent as extra_body) is
    retried without it and isn't sent it again."""
    server = str(getattr(client, "base_url", "") or "")
    if "extra_body" in kwargs and server in _TTS_LANGUAGE_REJECTED:
        kwargs = {k: v for k, v in kwargs.items() if k != "extra_body"}
    backoff = 2.0
    for attempt in range(max_retries):
        try:
            try:
                resp = client.audio.speech.create(**kwargs)
            except TypeError:
                k = dict(kwargs)
                k.pop("instructions", None)
                k.pop("extra_body", None)
                resp = client.audio.speech.create(**k)
            _record_tts_usage(len(kwargs.get("input", "") or ""))
            return resp
        except Exception as e:
            if "extra_body" in kwargs and getattr(e, "status_code", None) in (400, 422):
                plain = {k: v for k, v in kwargs.items() if k != "extra_body"}
                resp = _openai_speech_create(client, plain, max(1, max_retries - attempt - 1))
                # The same line went through without the field, so the field was the problem.
                if server not in _TTS_LANGUAGE_REJECTED:
                    _TTS_LANGUAGE_REJECTED.add(server)
                    _LOG.info(f"ℹ️  {server or 'The speech server'} rejected the language field; "
                              f"sending requests without it")
                return resp
            if _is_transient_error(e) and attempt < max_retries - 1:
                time.sleep(backoff + random.uniform(0, 1))
                backoff = min(backoff * 2, 30)
                continue
            if getattr(e, "status_code", None) in (401, 403) and \
                    "api.openai.com" not in server and server not in _TTS_KEY_HINTED:
                _TTS_KEY_HINTED.add(server)
                _LOG.warning(f"⚠️  {server or 'The speech server'} wants a key. OPENAI_API_KEY "
                             f"isn't sent to a self-hosted server; set OPENAI_TTS_API_KEY "
                             f"(or --openai-tts-api-key) to the key it expects")
            raise


# Voice pool for per-speaker assignment under --diarize (the same names --openai-voice accepts).
# Ordered contrast-first: the earliest voices are the most audibly distinct from one another, so
# the common two- or three-speaker case gets an obvious separation (a deep male, then a bright
# female, then an expressive voice) instead of two similar mid-range voices.
OPENAI_TTS_VOICE_POOL = ["onyx", "nova", "fable", "shimmer", "echo", "alloy",
                         "ash", "ballad", "coral", "sage", "verse"]


async def generate_openai_tts(subs, client, voice: str, model: str, instructions: str,
                             lang_code: str, concat_list: list, temp_files: list,
                             work_dir: Path, enable_stretch: bool,
                             quality_gate: bool = False, asr_model=None,
                             emotion_detection: bool = False, concurrency: int = 1,
                             speaker_voices: Optional[Dict[str, str]] = None,
                             media_ms: Optional[float] = None,
                             server_language: Optional[str] = None):
    """Speech via OpenAI TTS (gpt-4o-mini-tts): multilingual, instructable delivery, no
    cloning. With emotion_detection an LLM tags each line with a delivery direction (A2 T1).
    Timeline, placement and scoring come from synthesize_timeline. server_language is sent
    as a `language` field, which self-hosted multilingual servers (Chatterbox, VoiceStudio)
    read to pick the language; OpenAI's own API has no such field, so it stays None there."""
    sample_rate = 24000
    extra = {"extra_body": {"language": server_language}} if server_language else {}

    # A2 T1: one cached LLM pass over the whole job, before any synthesis.
    deliveries: List[str] = []
    if emotion_detection:
        cache = work_dir / "deliveries.json"
        if cache.exists():
            try:
                deliveries = json.loads(cache.read_text(encoding="utf-8"))
            except Exception:
                deliveries = []
        if not isinstance(deliveries, list) or len(deliveries) != len(subs):
            _LOG.info("🎭 Inferring per-line delivery directions (LLM)...")
            deliveries = infer_delivery_llm([s.text for s in subs], client)
            try:
                cache.write_text(json.dumps(deliveries, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass

    def _render(i, text, final_file, target_duration):
        raw_file = work_dir / f"otts_raw_{i}.wav"
        hint = _delivery_hint(i, deliveries, subs[i].text)
        seg_instr = _build_tts_instructions(instructions, hint)
        seg_voice = voice
        if speaker_voices:
            seg_voice = speaker_voices.get(getattr(subs[i], "speaker", None), voice)
        kwargs = {"model": model, "voice": seg_voice, "input": text, "response_format": "wav",
                  **extra}
        if seg_instr:
            kwargs["instructions"] = seg_instr
        resp = _openai_speech_create(client, kwargs)
        Path(raw_file).write_bytes(resp.content)
        if not _has_content(raw_file, 1000):
            _LOG.warning(f"OpenAI TTS returned empty audio for segment {i}: {text[:40]}")
            return False
        temp_files.append(str(raw_file))
        return _prepare_clip(raw_file, final_file, sample_rate)

    # A style or per-line emotion can occasionally garble one line. Only then is a neutral
    # re-render worth an extra API call — with no added direction, a bad take isn't style-caused.
    _retry_enabled = bool((instructions or "").strip() or emotion_detection)

    def _regenerate(i, text, final_file, target_duration):
        """Quality-gate retry: if a take scores badly, re-render it ONCE with neutral delivery
        (the locked timing guard only — no operator style, no emotion hint), the usual cause of
        a garbled instructable-TTS line. Keep whichever take scores better. --quality-gate only."""
        if not (quality_gate and _retry_enabled and asr_model is not None
                and _has_content(final_file, 1000)):
            return None
        best = score_speech(str(final_file), text, asr_model=asr_model, lang=lang_code)
        if best["ok"]:
            return best
        cand_raw = work_dir / f"otts_rawcand_{i}.wav"
        cand_fin = work_dir / f"otts_fincand_{i}.wav"
        try:
            kwargs = {"model": model, "voice": voice, "input": text, "response_format": "wav",
                      "instructions": _build_tts_instructions("", ""), **extra}  # guard only
            resp = _openai_speech_create(client, kwargs)
            cand_raw.write_bytes(resp.content)
        except Exception as e:
            _LOG.debug(f"neutral retry failed for segment {i}: {e}")
            return best
        if not _has_content(cand_raw, 1000) or not _prepare_clip(cand_raw, cand_fin, sample_rate):
            _safe_unlink(cand_raw, cand_fin)
            return best
        cand = score_speech(str(cand_fin), text, asr_model=asr_model, lang=lang_code)
        if _score_better(cand, best):
            shutil.copyfile(str(cand_fin), str(final_file))
            best = cand
            _LOG.info(f"♻️  segment {i}: re-rendered neutral → "
                      f"{'ok' if best['ok'] else 'best-effort'} (wer {best.get('wer', 'n/a')})")
        _safe_unlink(cand_raw, cand_fin)
        return best

    await synthesize_timeline(
        subs, engine="openai", prefix="otts", sample_rate=sample_rate, work_dir=work_dir,
        concat_list=concat_list, temp_files=temp_files, render=_render, on_ready=_regenerate,
        text_of=lambda s: normalize_tts_text(s.text),
        desc="OpenAI TTS", unit="phrase",
        quality_gate=quality_gate, asr_model=asr_model, gate_lang=lang_code,
        media_ms=media_ms, concurrency=concurrency, enable_stretch=enable_stretch)


# ── Gemini TTS ──
# Google's speech models, through the Gemini API's generateContent with an AUDIO response. No
# SDK: one HTTPS call per line with requests, which Voxa already depends on.
GEMINI_TTS_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_GEMINI_TTS_MODEL = "gemini-3.8-flash-tts"
DEFAULT_GEMINI_VOICE = "Charon"
# The prebuilt voices (speechConfig's voiceName), with the character Google gives each. Each
# speaks every language the model does.
GEMINI_VOICES = {
    "Achernar": "soft", "Achird": "friendly", "Algenib": "gravelly", "Algieba": "smooth",
    "Alnilam": "firm", "Aoede": "breezy", "Autonoe": "bright", "Callirrhoe": "easy-going",
    "Charon": "informative", "Despina": "smooth", "Enceladus": "breathy", "Erinome": "clear",
    "Fenrir": "excitable", "Gacrux": "mature", "Iapetus": "clear", "Kore": "firm",
    "Laomedeia": "upbeat", "Leda": "youthful", "Orus": "firm", "Puck": "upbeat",
    "Pulcherrima": "forward", "Rasalgethi": "informative", "Sadachbia": "lively",
    "Sadaltager": "knowledgeable", "Schedar": "even", "Sulafat": "warm", "Umbriel": "easy-going",
    "Vindemiatrix": "gentle", "Zephyr": "bright", "Zubenelgenubi": "casual",
}
GEMINI_TTS_TRIES = 6          # requests per line before a busy or failing API stops it
GEMINI_MAX_WAIT_S = 60.0      # the longest Voxa waits when the API asks it to retry later
GEMINI_SAMPLE_RATE = 24000    # what Gemini's speech models return


def gemini_api_key() -> Optional[str]:
    """The key Gemini speech uses: GEMINI_API_KEY, or GOOGLE_API_KEY as Google's own tools
    also read it."""
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or None


def _gemini_retry_delay(error: Dict, attempt: int) -> float:
    """How long to wait before asking again: the RetryInfo delay the API sent with a 429
    ("42s"), else a doubling backoff, at most GEMINI_MAX_WAIT_S. Pure."""
    for detail in (error or {}).get("details", []) or []:
        if str(detail.get("@type", "")).endswith("RetryInfo"):
            match = re.fullmatch(r"\s*([\d.]+)s\s*", str(detail.get("retryDelay", "")))
            if match:
                return min(GEMINI_MAX_WAIT_S, float(match.group(1)) + 1.0)
    return min(GEMINI_MAX_WAIT_S, 2.0 * (2 ** attempt))


def _gemini_wav(part: Dict) -> bytes:
    """The audio of a response part as WAV bytes. Gemini sends a WAV file, or raw 16-bit PCM
    ("audio/L16;codec=pcm;rate=24000"), which gets a header here. Pure."""
    audio = base64.b64decode(part.get("data") or b"")
    mime = str(part.get("mimeType", "")).lower()
    if "wav" in mime or audio[:4] == b"RIFF":
        return audio
    match = re.search(r"rate=(\d+)", mime)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(match.group(1)) if match else GEMINI_SAMPLE_RATE)
        w.writeframes(audio)
    return out.getvalue()


def gemini_speak(text: str, voice: str, model: str, language: Optional[str], key: str, *,
                 timeout: float = 120.0, sleep: Callable[[float], None] = time.sleep) -> bytes:
    """`text` spoken by Gemini as WAV bytes, or b"" when it answered without audio (the line
    is then voiced again by the timeline). A busy API (429, 5xx) or a dropped connection is
    asked again, after the delay it names; a refusal it won't change its mind on (a bad key,
    an unknown voice) raises TTSError at once. The key goes in a header, never in a message."""
    speech: Dict = {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}
    if language:
        speech["languageCode"] = language
    body = {"contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": speech}}
    url = GEMINI_TTS_URL.format(model=model)
    last = ""
    for attempt in range(GEMINI_TTS_TRIES):
        try:
            resp = requests.post(url, json=body, timeout=timeout,
                                 headers={"x-goog-api-key": key})
        except requests.RequestException as e:
            last = f"{type(e).__name__}"
            sleep(_gemini_retry_delay({}, attempt))
            continue
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if resp.status_code == 200:
            for part in (((data.get("candidates") or [{}])[0].get("content") or {})
                         .get("parts") or []):
                if part.get("inlineData", {}).get("data"):
                    return _gemini_wav(part["inlineData"])
            return b""
        error = data.get("error") or {}
        message = str(error.get("message") or resp.reason or "")[:300]
        if resp.status_code in (429, 500, 502, 503, 504):
            last = f"{resp.status_code} {message}"
            sleep(_gemini_retry_delay(error, attempt))
            continue
        raise TTSError(f"Gemini TTS refused the request ({resp.status_code}): {message}")
    raise TTSError(f"Gemini TTS didn't answer after {GEMINI_TTS_TRIES} tries ({last}). A key "
                   f"on the free tier allows only a few requests a minute; --tts-workers 1 "
                   f"asks more slowly")


async def _tts_gemini(subs, args, work_dir, video_path, gate_asr, logger):
    key = gemini_api_key()
    if not key:
        raise TTSError("Gemini TTS needs an API key: set GEMINI_API_KEY "
                       "(make one at aistudio.google.com/apikey)")
    model = getattr(args, "gemini_tts_model", None) or DEFAULT_GEMINI_TTS_MODEL
    voice = getattr(args, "gemini_voice", None) or DEFAULT_GEMINI_VOICE
    language = args.target_lang
    logger.info(f"🎙️  Gemini TTS: {model} / voice '{voice}', language {language}")
    speaker_voices = None
    if getattr(args, "diarize", False):
        configured = _parse_speaker_voices(getattr(args, "speaker_voices", None))
        pool = [voice] + [v for v in GEMINI_VOICES if v != voice]
        speaker_voices = _resolve_speaker_voices([s.speaker for s in subs], pool, configured)
        if speaker_voices:
            logger.info(f"🗣️  Per-speaker voices: "
                        f"{', '.join(f'{k}→{v}' for k, v in speaker_voices.items())}")
    concat_list, temp_files = [], []

    def _render(i, text, final_file, target_duration):
        raw_file = work_dir / f"gtts_raw_{i}.wav"
        seg_voice = voice
        if speaker_voices:
            seg_voice = speaker_voices.get(getattr(subs[i], "speaker", None), voice)
        audio = gemini_speak(text, seg_voice, model, language, key)
        _record_tts_usage(len(text))
        if not audio:
            _LOG.warning(f"Gemini TTS answered segment {i} without audio: {text[:40]}")
            return False
        raw_file.write_bytes(audio)
        if not _has_content(raw_file, 1000):
            return False
        temp_files.append(str(raw_file))
        return _prepare_clip(raw_file, final_file, GEMINI_SAMPLE_RATE)

    await synthesize_timeline(
        subs, engine="gemini", prefix="gtts", sample_rate=GEMINI_SAMPLE_RATE,
        work_dir=work_dir, concat_list=concat_list, temp_files=temp_files, render=_render,
        text_of=lambda s: normalize_tts_text(s.text), desc="Gemini TTS", unit="phrase",
        quality_gate=args.quality_gate, asr_model=gate_asr,
        gate_lang=language[:2].lower(), media_ms=_media_ms(video_path),
        concurrency=max(1, getattr(args, "tts_workers", 4)),
        enable_stretch=not args.no_stretch)
    log_tts_usage_summary(model, getattr(args, "tts_price", None), engine="Gemini TTS")
    return concat_list, temp_files


# ─────────────────────────────────────────────
#  Existing code below — unchanged
# ─────────────────────────────────────────────

class _JsonFormatter(logging.Formatter):
    """Emit each log record as a single JSON object (structured logging)."""
    def format(self, record):
        return json.dumps({
            "ts": datetime.now().isoformat(timespec="seconds"),
            "level": record.levelname,
            "message": record.getMessage(),
        }, ensure_ascii=False)


class Logger:
    """Configure the "voxa" logger for one CLI run: a file in the workspace plus the console.

    Only that named logger is touched. This used to call logging.basicConfig(force=True),
    which silently replaced the root logger's handlers — acceptable in a script, hostile in
    an importable module. With --verbose the same handlers are additionally attached to the
    root logger so third-party libraries (httpx, openai) become visible; at normal levels
    their chatter stays out of the way.
    """
    def __init__(self, work_dir: Path, level: int = logging.INFO, json_format: bool = False):
        self.log_file = work_dir / "voxa.log"
        formatter = _JsonFormatter() if json_format else \
            logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
        handlers = [
            logging.FileHandler(self.log_file, encoding='utf-8'),
            logging.StreamHandler(),
        ]
        for h in handlers:
            h.setFormatter(formatter)

        self.logger = _LOG
        # The run's RunMetrics while process_video runs: it hears the [n/7] lines.
        self.metrics: Optional["RunMetrics"] = None
        self.logger.setLevel(level)
        for h in list(self.logger.handlers):   # a batch run reconfigures within one process
            self.logger.removeHandler(h)
        for h in handlers:
            self.logger.addHandler(h)
        self.logger.propagate = False

        if level <= logging.DEBUG:
            root = logging.getLogger()
            root.setLevel(level)
            for h in handlers:
                root.addHandler(h)

    def info(self, msg):
        if self.metrics is not None:
            self.metrics.on_line(str(msg))
        self.logger.info(msg)

    def warning(self, msg): self.logger.warning(msg)
    def error(self, msg): self.logger.error(msg)
    def debug(self, msg): self.logger.debug(msg)


# ── Threads and metrics (audit WP-06, F-01) ──
# The thread pools the budget sets, in the processes a run starts. torch.compile's own pool
# of compiling processes (TORCHINDUCTOR_COMPILE_THREADS) is sized from the visible cores too.
THREAD_ENV = ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
              "NUMEXPR_NUM_THREADS", "TORCHINDUCTOR_COMPILE_THREADS")


def parse_cpu_max(text: str) -> Optional[float]:
    """The CPUs a cgroup v2 `cpu.max` ("<quota> <period>" or "max <period>") allows, or None
    for no limit or text that can't be read. Pure."""
    parts = (text or "").split()
    if len(parts) != 2 or parts[0] == "max":
        return None
    try:
        quota, period = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    return quota / period if quota > 0 and period > 0 else None


def parse_cfs_quota(quota_text: str, period_text: str) -> Optional[float]:
    """The CPUs a cgroup v1 `cpu.cfs_quota_us` / `cpu.cfs_period_us` allow (-1: no limit),
    or None. Pure."""
    try:
        quota, period = int((quota_text or "").strip()), int((period_text or "").strip())
    except ValueError:
        return None
    return quota / period if quota > 0 and period > 0 else None


def _cgroup_dirs(base: Path, own: str) -> List[Path]:
    """This process's cgroup folder under `base` and each one above it, up to `base`: a
    limit set on any of them applies. Pure."""
    dirs, rel = [], PurePosixPath(own or "/")
    while True:
        dirs.append(base.joinpath(*rel.parts[1:]))
        if rel == rel.parent:
            return dirs
        rel = rel.parent


def cgroup_cpu_quota(root: Path = Path("/sys/fs/cgroup"),
                     proc_cgroup: Path = Path("/proc/self/cgroup")) -> Optional[float]:
    """The tightest CPU quota on this process's cgroup (v2 `cpu.max`, else v1 CFS) and the
    ones above it, in CPUs; None with no quota or no cgroups (Windows, macOS)."""
    try:
        lines = proc_cgroup.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    v2_own, v1_own = "/", "/"
    for line in lines:
        hierarchy, _, rest = line.partition(":")
        controllers, _, path = rest.partition(":")
        if hierarchy == "0" and controllers == "":
            v2_own = path
        elif "cpu" in controllers.split(","):
            v1_own = path
    found: List[float] = []

    def read(path: Path) -> Optional[str]:
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            return None

    # A container usually sees its own cgroup as the root, while /proc/self/cgroup names
    # its path on the host: the walk up from that path ends at the root, which is read too.
    for folder in _cgroup_dirs(root, v2_own):
        text = read(folder / "cpu.max")
        if text is not None and (cpus := parse_cpu_max(text)):
            found.append(cpus)
    if not found:
        for mount in ("cpu", "cpu,cpuacct", "cpuacct,cpu"):
            for folder in _cgroup_dirs(root / mount, v1_own):
                quota = read(folder / "cpu.cfs_quota_us")
                period = read(folder / "cpu.cfs_period_us")
                if quota is not None and period is not None and (
                        cpus := parse_cfs_quota(quota, period)):
                    found.append(cpus)
    return min(found) if found else None


def combine_cpu_limits(visible: Optional[int], affinity: Optional[int],
                       quota: Optional[float]) -> int:
    """The CPUs a run can really use: the fewest of the cores it sees, the cores it may run
    on and its CPU quota (31.1 CPUs → 31), at least 1. Pure."""
    limits = [n for n in (visible, affinity) if n]
    if quota:
        limits.append(max(1, int(quota)))
    return max(1, min(limits)) if limits else 1


def cpu_limits() -> Dict[str, Any]:
    """What limits this process's CPUs: {"visible", "affinity", "quota", "effective"}."""
    visible = os.cpu_count()
    try:
        affinity: Optional[int] = len(os.sched_getaffinity(0))  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        affinity = None
    quota = cgroup_cpu_quota()
    return {"visible": visible, "affinity": affinity, "quota": quota,
            "effective": combine_cpu_limits(visible, affinity, quota)}


def effective_cpus() -> int:
    """The CPUs this process can really use (audit F-01): os.cpu_count() counts the host's
    cores in a container, not its quota."""
    return cpu_limits()["effective"]


def describe_cpus(limits: Dict[str, Any]) -> str:
    """'31 of 256 cores (CPU quota)', or '12 cores' when nothing limits them. Pure."""
    effective, visible = limits["effective"], limits.get("visible") or limits["effective"]
    if effective >= visible:
        return f"{effective} cores"
    quota = limits.get("quota")
    why = ("CPU quota" if quota and int(quota) <= (limits.get("affinity") or visible)
           else "CPU affinity")
    return f"{effective} of {visible} cores ({why})"


def doctor_threads(limits: Dict[str, Any], preset: Optional[str] = None) -> str:
    """voxa doctor's Threads line: the CPU quota, the cores visible and the budget. Pure."""
    quota = limits.get("quota")
    seen = (f"CPU quota {quota:g} of {limits.get('visible')} visible cores" if quota
            else describe_cpus(limits))
    if preset:
        return f"{preset} (OMP_NUM_THREADS, kept); {seen}"
    one = thread_budget(limits["effective"])
    three = thread_budget(limits["effective"], 3)
    return (f"{one} for one dub, {three} each with 3 at once; {seen} "
            f"(--threads sets it)")


def thread_budget(cpus: Optional[int], jobs: int = 1, asked: Optional[int] = None) -> int:
    """How many threads one run's models may use: what --threads asks, else the CPUs it can
    use (effective_cpus) shared among the dubs running at once (VOXA_PARALLEL_JOBS, which
    voxa serve sets). Pure."""
    if asked:
        return max(1, int(asked))
    return max(1, (cpus or 1) // max(1, int(jobs or 1)))


def apply_thread_budget(asked: Optional[int] = None, environ=None) -> Tuple[int, str]:
    """Set the run's thread budget for torch, and for the processes it starts (the engines,
    through THREAD_ENV) when those aren't set already: a value the user set is never
    overwritten, and with no --threads it is the budget. Returns the threads and where the
    number came from."""
    environ = os.environ if environ is None else environ
    preset = environ.get("OMP_NUM_THREADS", "")
    if preset and not asked:
        try:
            threads, source = max(1, int(preset)), "OMP_NUM_THREADS"
        except ValueError:
            limits = cpu_limits()
            threads, source = thread_budget(limits["effective"]), describe_cpus(limits)
    else:
        try:
            jobs = max(1, int(environ.get("VOXA_PARALLEL_JOBS") or 1))
        except ValueError:
            jobs = 1
        limits = cpu_limits()
        threads = thread_budget(limits["effective"], jobs, asked)
        source = ("--threads" if asked else
                  describe_cpus(limits) + (f" / {jobs} dubs at once" if jobs > 1 else ""))
        for name in THREAD_ENV:
            environ.setdefault(name, str(threads))
    if torch is not None:
        try:
            torch.set_num_threads(threads)
        except Exception:
            pass
    return threads, source


def peak_memory_mb() -> Optional[float]:
    """This process's peak resident memory so far, in MB (None where it can't be read)."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class _Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            counters = _Counters()
            counters.cb = ctypes.sizeof(_Counters)
            # Typed on a WinDLL of its own: untyped, the call fails on 64-bit Windows, and
            # typing ctypes.windll's shared function would change it for everyone.
            read = ctypes.WinDLL("psapi").GetProcessMemoryInfo
            read.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
            read.restype = wintypes.BOOL
            this_process = wintypes.HANDLE(-1)          # GetCurrentProcess's pseudo-handle
            if not read(this_process, ctypes.byref(counters), counters.cb):
                return None
            return round(counters.PeakWorkingSetSize / 2 ** 20, 1)
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # Linux counts kilobytes, macOS bytes.
        return round(peak / (2 ** 20 if sys.platform == "darwin" else 1024), 1)
    except Exception:
        return None


def peak_vram_mb() -> Optional[float]:
    """The most GPU memory torch held in this run, in MB, when it used CUDA."""
    try:
        if torch is not None and torch.cuda.is_available() and torch.cuda.is_initialized():
            return round(torch.cuda.max_memory_allocated() / 2 ** 20, 1)
    except Exception:
        pass
    return None


STAGE_NAMES = {1: "extract_audio", 2: "clean_audio", 3: "transcription", 4: "merge_sentences",
               5: "translation", 6: "synthesis", 7: "assembly"}
_STAGE_LINE = re.compile(r"\s*\[(\d)/7\]")


class RunMetrics:
    """How long each step of one run took and what it used, written to
    <video>_work/metrics.json when the run ends, a failed one too. A step starts with its
    [n/7] line, which Logger.info passes on; one taken from an earlier run ("✓ … already
    completed", given, or skipped) is marked skipped."""

    def __init__(self, clock: Callable[[], float] = time.perf_counter):
        self.clock = clock
        self.started = clock()
        self.stages: Dict[str, Dict] = {}
        self.work_dir: Optional[Path] = None
        self.media_seconds: Optional[float] = None
        self.device: Optional[str] = None          # the one transcription ran on
        self.synthesis: Optional[Dict] = None      # what synthesize_timeline saw (note_synthesis)
        self._open: Optional[Tuple[str, float, bool]] = None

    def on_line(self, line: str) -> None:
        match = _STAGE_LINE.match(line)
        if match:
            self.stage(STAGE_NAMES.get(int(match.group(1)), match.group(1)), skipped="✓" in line)

    def stage(self, name: str, skipped: bool = False) -> None:
        self._close()
        self._open = (name, self.clock(), skipped)

    def _close(self) -> None:
        if self._open is None:
            return
        name, began, skipped = self._open
        self.stages[name] = {"seconds": round(self.clock() - began, 2),
                             **({"skipped": True} if skipped else {})}
        self._open = None

    def note_synthesis(self, lines: int, lags_ms: Sequence[float], flagged: Optional[int],
                       checked: int) -> None:
        """The voiced lines, how late each was placed against its source (drift) and, with
        the quality gate, how many it flagged of those it checked."""
        lags = sorted(max(0.0, float(x)) for x in lags_ms)
        median = None
        if lags:
            mid = len(lags) // 2
            median = lags[mid] if len(lags) % 2 else (lags[mid - 1] + lags[mid]) / 2
        self.synthesis = {
            "lines": int(lines),
            "drift_ms": {"median": round(median) if median is not None else None,
                         "max": round(lags[-1]) if lags else None},
            "flagged": flagged, "checked": int(checked),
        }

    def report(self, status: Optional[int], args=None) -> Dict:
        self._close()
        total = round(self.clock() - self.started, 2)
        media = self.media_seconds
        synth = self.synthesis or {}
        voiced = synth.get("lines")
        synth_s = (self.stages.get("synthesis") or {}).get("seconds")
        return {
            "voxa": __version__, "status": "done" if status == 0 else "failed",
            "stages": self.stages, "total_seconds": total,
            "media_seconds": round(media, 2) if media else None,
            "rtf": round(total / media, 3) if media else None,
            "peak_memory_mb": peak_memory_mb(), "peak_vram_mb": peak_vram_mb(),
            "threads": getattr(args, "threads_used", None),
            "device": self.device or getattr(args, "device", None),
            "whisper_model": getattr(args, "whisper_model", None),
            "whisper_backend": getattr(args, "whisper_backend", None),
            "translator": getattr(args, "translator", None),
            "tts": getattr(args, "tts", None), "target_lang": getattr(args, "target_lang", None),
            "lines": voiced,
            "sec_per_line": (round(synth_s / voiced, 3)
                             if voiced and synth_s is not None
                             and not self.stages["synthesis"].get("skipped") else None),
            "drift_ms": synth.get("drift_ms"),
            "flagged": synth.get("flagged"), "checked": synth.get("checked"),
            "finished": datetime.now().isoformat(timespec="seconds"),
        }

    def write(self, status: Optional[int], args=None) -> Optional[Path]:
        if self.work_dir is None or not self.work_dir.is_dir():
            return None
        path = self.work_dir / "metrics.json"
        partial = path.with_suffix(".json.part")
        try:
            partial.write_text(json.dumps(self.report(status, args), indent=2), encoding="utf-8")
            os.replace(partial, path)
        except OSError:
            return None
        return path


# The RunMetrics of the run in progress, for the synthesis loop to report into.
_ACTIVE_METRICS: Optional[RunMetrics] = None


class StateManager:
    """Manages processing state for smart resume"""
    def __init__(self, work_dir: Path):
        self.state_file = work_dir / "state.json"
        self.state = self.load_state()

    def load_state(self) -> Dict:
        if self.state_file.exists():
            with open(self.state_file, 'r') as f:
                return json.load(f)
        return {'steps_completed': [], 'last_update': None}

    def save_state(self):
        self.state['last_update'] = datetime.now().isoformat()
        with open(self.state_file, 'w') as f:
            json.dump(self.state, f, indent=2)

    def _signatures(self) -> Dict:
        # setdefault so state files written before signatures existed still work.
        return self.state.setdefault('signatures', {})

    def mark_completed(self, step: str, signature: Optional[str] = None):
        if step not in self.state['steps_completed']:
            self.state['steps_completed'].append(step)
        if signature is not None:
            self._signatures()[step] = signature
        self.save_state()

    def mark_incomplete(self, step: str):
        """The step has to run again, though with the same parameters (its input changed)."""
        if step in self.state['steps_completed']:
            self.state['steps_completed'].remove(step)
            self.save_state()

    def set_signature(self, step: str, signature: str):
        """Record the parameters a step is being run with, before it completes, so an
        interrupted run can tell a same-parameter resume from a changed-parameter rerun."""
        self._signatures()[step] = signature
        self.save_state()

    def signature_of(self, step: str) -> Optional[str]:
        return self.state.get('signatures', {}).get(step)

    def is_completed(self, step: str) -> bool:
        return step in self.state['steps_completed']

    def is_valid(self, step: str, signature: str) -> bool:
        """A step may be reused only if it completed AND with the same parameters. This is
        what stops a Turkish dub's cached translation/speech from being served for an
        Azerbaijani run in the same <video>_work directory."""
        return self.is_completed(step) and self.signature_of(step) == signature


# Checkpointed pipeline stages, in dependency order. A stage's signature is CUMULATIVE —
# it hashes its own output-affecting parameters plus every upstream stage's — so changing
# an early parameter (e.g. the Whisper model) invalidates that stage and everything after
# it, not just the stage itself. This is what fixes the stale-work-directory bug: dubbing
# the same video to a second language reuses transcription but regenerates translation and
# speech, instead of silently returning the first language's audio.
def _file_sig(path: str) -> str:
    """A cheap content signature (size + mtime) for a file, so a change to it invalidates the
    cached stage that consumed it. Returns 'missing' when the file is absent."""
    try:
        st = Path(path).stat()
        return f"{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        return "missing"


_PIPELINE_STAGES = ["extract_audio", "audio_enhancement", "transcription",
                    "merge_sentences", "translation", "synthesis"]


def _stage_own_params(stage: str, args) -> Dict:
    """The output-affecting parameters for one stage. Never includes API keys (they must
    not sit in state.json and must not invalidate a cache). extract_audio and
    audio_enhancement depend only on the source video, which is already covered by the
    input_sig check, so they contribute nothing here."""
    if stage == "transcription":
        params = {"whisper_model": args.whisper_model,
                  "whisper_backend": args.whisper_backend}
        # Only when given, so a run without it keeps its exact previous signature.
        if getattr(args, "source_lang", None):
            params["source_lang"] = args.source_lang
        # Provided subtitles stand in for Whisper; their content must invalidate the cache.
        srt = getattr(args, "subtitles", None)
        if srt:
            params["subtitles"] = _file_sig(srt)
        return params
    if stage == "merge_sentences":
        # The non-speech filter runs every load, but merged_sentences.json is cached, so a
        # threshold change must invalidate the merge (and downstream), not the transcript.
        params = {"max_sentence_duration": args.max_sentence_duration,
                  "no_speech_threshold": args.no_speech_threshold}
        # Diarization runs as part of the merge step, so its parameters live here. Only added
        # when enabled, so a run without --diarize keeps its exact previous signature.
        if getattr(args, "diarize", False):
            params["diarize"] = True
            params["num_speakers"] = getattr(args, "num_speakers", None)
            # Only recorded when set, so an existing --diarize run keeps its exact signature.
            if getattr(args, "min_speakers", None):
                params["min_speakers"] = args.min_speakers
            if getattr(args, "max_speakers", None):
                params["max_speakers"] = args.max_speakers
        return params
    if stage == "translation":
        model = getattr(args, f"{args.translator}_model", None)   # None for google
        params = {"target_lang": args.target_lang, "translator": args.translator,
                  "model": model, "speech_rate": args.speech_rate,
                  "llm_batch_size": args.llm_batch_size, "parallel": args.parallel}
        # Only when given, so a run without one keeps its exact previous signature.
        terms = getattr(args, "glossary_terms", None)
        if terms:
            params["glossary"] = [list(t) for t in terms]
        return params
    if stage == "synthesis":
        params = {"target_lang": args.target_lang, "tts": args.tts,
                  "no_stretch": args.no_stretch, "detect_emotion": args.detect_emotion,
                  "auto_rate": args.auto_rate, "voice_sample": args.voice_sample,
                  "quality_gate": args.quality_gate, "gate_model": args.gate_model,
                  "openai_voice": getattr(args, "openai_voice", None),
                  "openai_tts_model": getattr(args, "openai_tts_model", None),
                  "openai_tts_base_url": getattr(args, "openai_tts_base_url", None),
                  "openai_tts_instructions": getattr(args, "openai_tts_instructions", None),
                  # Version 1 clips were sped up (up to 2.5x) as they were made, so _plan_line
                  # can't place them; raising this voices a work dir's lines again.
                  "clips": 2}
        # Only recorded when set, so a run without it keeps its exact previous signature.
        if getattr(args, "speaker_voices", None):
            params["speaker_voices"] = args.speaker_voices
        if getattr(args, "edge_voice", None):
            params["edge_voice"] = args.edge_voice
        # Only for Gemini runs, so the other engines' runs keep their exact signatures.
        if args.tts == "gemini":
            params["gemini_voice"] = getattr(args, "gemini_voice", None)
            params["gemini_tts_model"] = getattr(args, "gemini_tts_model", None)
        return params
    return {}


def stage_signature(stage: str, args) -> str:
    """Short cumulative hash of this stage's parameters and all upstream stages'."""
    idx = _PIPELINE_STAGES.index(stage)
    chain = {s: _stage_own_params(s, args) for s in _PIPELINE_STAGES[:idx + 1]}
    blob = json.dumps(chain, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


# Files produced by the synthesis stage. When synthesis is rerun with changed parameters,
# these are cleared first — otherwise synthesize_timeline's per-segment cache (keyed only
# by engine prefix and index, not by language) would reuse the previous run's clips.
_SYNTHESIS_ARTIFACT_GLOBS = ["edge_*", "otts_*", "gtts_*", "xtts_*", "piper_*", "cbx_*",
                             "vcpm_*", "fill_*"]
_SYNTHESIS_ARTIFACT_FILES = ["voiceover.wav", "voiceover_normalized.wav",
                             "deliveries.json", "concat_list.txt", "synthesized_lines.json"]


def _purge_synthesis_artifacts(work_dir: Path) -> int:
    """Delete stale synthesis outputs, leaving the reusable source and translation stages
    (original_audio.wav, audio_clean.wav, transcript.json, merged_sentences.json,
    translated.json, subtitles_*.srt, auto_voice_sample.wav) intact. Returns the count."""
    removed = 0
    for pattern in _SYNTHESIS_ARTIFACT_GLOBS:
        for p in work_dir.glob(pattern):
            if p.is_file():
                _safe_unlink(p)
                removed += 1
    for name in _SYNTHESIS_ARTIFACT_FILES:
        p = work_dir / name
        if p.exists():
            _safe_unlink(p)
            removed += 1
    return removed


def reusable_stages(state: "StateManager", args) -> List[str]:
    """The stages a run with these parameters would skip, in pipeline order. Mirrors the
    per-step checks in process_video, which additionally confirm the artifact still exists;
    resume is sequential, so the first miss ends the chain."""
    done: List[str] = []
    for stage in _PIPELINE_STAGES:
        if stage in ("extract_audio", "audio_enhancement"):
            ok = state.is_completed(stage)          # no parameters of their own
        else:
            ok = state.is_valid(stage, stage_signature(stage, args))
        if not ok:
            break
        done.append(stage)
    return done


def probe_duration(path: Path) -> Optional[float]:
    """Source duration in seconds via ffprobe, or None if it cannot be determined."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=20)
        return float(out.stdout.strip())
    except Exception:
        return None


def _has_audio(path) -> Optional[bool]:
    """Whether the file has an audio stream, via ffprobe; None when it can't be told (no
    ffprobe, unreadable file), which callers treat as "probably", so nothing is refused on a
    failed probe."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
             "stream=index", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=20)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    return bool(out.stdout.strip())


def _silent_video_problems(name: str, args, has_audio: Optional[bool]) -> List[str]:
    """Why a video with no audio track (has_audio False) can't be dubbed as asked. Without
    --subtitles there is no speech to transcribe; with them the video can be voiced from the
    script, except by a cloning engine that would copy the voice from the audio. Pure."""
    if has_audio is not False:
        return []
    if not getattr(args, "subtitles", None):
        return [f"{name} has no audio track, so there's no speech to transcribe. To voice a "
                f"silent video, give its script as subtitles: --subtitles script.srt"]
    if args.tts in CLONING_TTS and not getattr(args, "voice_sample", None):
        return [f"{name} has no audio track for {args.tts} to copy a voice from: pass "
                f"--voice-sample, or choose another --tts"]
    return []


def _media_ms(path) -> Optional[float]:
    """Total media duration in milliseconds — the room the final line may breathe into (it has
    no next line to protect) so a longer translation isn't compressed to its own window. None
    when the duration can't be probed, which just keeps the old own-window behaviour."""
    dur = probe_duration(Path(path))
    return dur * 1000.0 if dur else None


# ── Offline runs and the free services (audit WP-07) ──
NETWORK_TTS = ("edge", "openai", "gemini")
OFFLINE_ENV = ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "VOXA_NO_UPDATE_CHECK")
_WHISPER_FILES = {"turbo": "large-v3-turbo.pt", "large": "large-v3.pt"}


def _is_local_url(url: Optional[str]) -> bool:
    from urllib.parse import urlsplit
    host = (urlsplit(url or "").hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1")


def _whisper_on_disk(name: str) -> bool:
    """Whether openai-whisper's `name` model is in its cache, so it loads with no network."""
    root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "whisper"
    return (root / _WHISPER_FILES.get(name, f"{name}.pt")).exists()


def offline_problems(args) -> List[str]:
    """What stops an --offline run: an engine that works over the internet, a video from a
    link, or a model that isn't on this computer yet. Each says what to use instead."""
    if not getattr(args, "offline", False):
        return []
    problems = []
    if not getattr(args, "translation", None) and args.translator != "ollama":
        problems.append(f"--offline: {args.translator} translates over the internet; use "
                        f"--translator ollama, or give the lines with --translation FILE")
    speaks = not getattr(args, "subtitles_only", False)
    if speaks and args.tts in NETWORK_TTS and not (
            args.tts == "openai" and _is_local_url(getattr(args, "openai_tts_base_url", None))):
        problems.append(f"--offline: {args.tts} speaks over the internet; use --tts piper, "
                        f"chatterbox, voxcpm or xtts")
    if any(_looks_like_url(v) for v in getattr(args, "videos", [])):
        problems.append("--offline: a video from a link has to be downloaded first")
    if (not getattr(args, "subtitles", None) and args.whisper_backend == "openai"
            and not _whisper_on_disk(args.whisper_model)):
        problems.append(f"--offline: Whisper {args.whisper_model} isn't on this computer yet; "
                        f"run once online to fetch it, or choose a model you have")
    voice = _piper_voice(getattr(args, "target_lang", "")) if speaks and args.tts == "piper" \
        else None
    if voice and not (Path.home() / ".piper_models" / _piper_model_name(*voice[:3])).exists():
        problems.append(f"--offline: Piper's {voice[0]}-{voice[1]} voice isn't on this computer "
                        f"yet; run once online to fetch it")
    return problems


def service_check(service: str, lang: str) -> Dict:
    """Whether a free online service works from here right now, for `lang`: Google translates
    one short sentence into it, Edge says one in its first voice for it. {"ok": bool,
    "reason": "refused" | "failed" | None, "detail": str}. The console asks before a dub."""
    lang = (lang or "en").lower()
    try:
        if service == "google":
            if GoogleTranslator is None:
                return {"ok": False, "reason": "failed", "detail": "deep-translator missing"}
            # From a language other than the one asked for, or the answer is the question.
            source, text = (("es", "Buenos días") if lang.startswith("en")
                            else ("en", "Good morning"))
            out = _google(source, lang).translate(text)
            ok = bool(out) and out.strip().lower() != text.lower()
            return {"ok": ok, "reason": None if ok else "failed",
                    "detail": "" if ok else "answered without translating"}
        if service == "edge":
            voices = asyncio.run(voice_catalogue("edge", lang))
            if not voices:
                return {"ok": False, "reason": "failed", "detail": f"no Edge voice for {lang}"}
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                text = SAMPLE_LINES.get(lang.split("-")[0], SAMPLE_LINES.get("en", "Hello."))
                asyncio.run(speak_sample("edge", voices[0]["id"], text, Path(tmp) / "s.mp3"))
            return {"ok": True, "reason": None, "detail": voices[0]["id"]}
    except Exception as e:
        refused = service == "google" and _google_refused(e)
        return {"ok": False, "reason": "refused" if refused else "failed",
                "detail": f"{type(e).__name__}: {str(e)[:160]}"}
    return {"ok": False, "reason": "failed", "detail": f"unknown service {service}"}


def _edge_trouble() -> Optional[str]:
    """What is wrong with edge-tts here, or None when it loaded."""
    if edge_tts is not None:
        return None
    error = _EDGE_IMPORT_ERROR
    detail = f"{type(error).__name__}: {str(error).split(' (')[0][:120]}"
    broken = getattr(error, "name", None) if isinstance(error, ImportError) else None
    if error is None or broken == "edge_tts":
        what = "edge-tts isn't installed"
    elif broken:
        what = f"edge-tts is installed, but the package {broken} won't load ({detail})"
    else:
        what = f"edge-tts won't load ({detail})"
    return what


def edge_problem() -> Optional[str]:
    """Why Edge can't speak here, with the command that fixes it, or None when it can."""
    trouble = _edge_trouble()
    if trouble is None:
        return None
    return (f"Edge can't speak: {trouble}. Reinstall Voxa: {_reinstall_hint()}, or choose "
            f"another --tts")


def plan_blockers(args) -> List[str]:
    """Everything that would stop this run, phrased for the dry-run report. Mirrors the
    preflight checks in cli(), which fail on the first one; a dry run lists them all so a
    misconfigured setup can be fixed in one pass."""
    problems: List[str] = []
    if args.translator in LLM_PROVIDERS:
        info = LLM_PROVIDERS[args.translator]
        if not (getattr(args, f"{args.translator}_api_key", None)
                or os.environ.get(info["env_key"])):
            problems.append(f"no API key for the {args.translator} translator — "
                            f"set {info['env_key']}")
    if args.tts == "openai" and not getattr(args, "openai_tts_base_url", None):
        if not (getattr(args, "openai_api_key", None) or os.environ.get("OPENAI_API_KEY")):
            problems.append("no API key for OpenAI speech — set OPENAI_API_KEY, or point "
                            "--openai-tts-base-url at a compatible server")
    if args.tts == "gemini" and not gemini_api_key():
        problems.append("no API key for Gemini speech — set GEMINI_API_KEY")
    sample = getattr(args, "voice_sample", None)
    if args.tts in CLONING_TTS and sample and not Path(sample).exists():
        problems.append(f"voice sample not found: {sample}")
    if (args.tts == "edge" and not getattr(args, "subtitles_only", False)
            and edge_problem()):
        problems.append(edge_problem())
    if args.tts == "piper" and _piper_voice(getattr(args, "target_lang", "")) is None:
        problems.append(f"no Piper voice is mapped for '{args.target_lang}' — add one to "
                        "PIPER_VOICES or choose another --tts")
    if args.tts in ENGINE_TTS:
        problems.extend(_engine_problems(args.tts, getattr(args, "target_lang", "")))
    if getattr(args, "separate", False):
        problems.extend(_separation_problems())
    problems.extend(_transcriber_problems(args))
    problems.extend(offline_problems(args))
    if any(_looks_like_url(v) and direct_source(v) is None
           for v in getattr(args, "videos", [])) and not _ytdlp_available():
        problems.append(_YTDLP_HINT)
    for video in getattr(args, "videos", []):
        if not _looks_like_url(video) and Path(video).is_file():
            problems.extend(_silent_video_problems(Path(video).name, args, _has_audio(video)))
    srt = getattr(args, "subtitles", None)
    if srt and not Path(srt).exists():
        problems.append(f"subtitles file not found: {srt}")
    given = getattr(args, "translation", None)
    if given:
        try:
            load_translation(given)
        except OSError:
            problems.append(f"translation file not found: {given}")
        except ValueError as e:
            problems.append(f"can't use the translation in {given}: {e}")
    if getattr(args, "diarize", False):
        if srt:
            problems.append("--diarize is not usable with --subtitles yet (it needs the audio)")
        elif not _pyannote_available():
            problems.append(_PYANNOTE_HINT)
    return problems


def build_run_plan(video_name: str, args, *, work_dir: Path, output_file: Path,
                   duration: Optional[float] = None,
                   reusable: Sequence[str] = (),
                   blockers: Sequence[str] = ()) -> List[str]:
    """The report --dry-run prints: what this run would do, without doing any of it.

    Pure — it neither reads nor writes anything, so the caller gathers the facts and the
    formatting stays testable."""
    def row(label: str, value: str) -> str:
        return f"   {label:<13}{value}"

    length = f"  ({duration:.1f}s)" if duration else ""
    lines = [f"🔎 Dry run — {video_name}{length}", ""]

    if getattr(args, "subtitles", None):
        lines.append(row("transcribe", f"skipped — using {args.subtitles}"))
    elif args.whisper_backend == "gigaam":
        lines.append(row("transcribe", f"gigaam (whisper {args.whisper_model} for a language "
                                       f"it doesn't know)"))
    else:
        lines.append(row("transcribe", f"whisper {args.whisper_model} "
                                       f"({args.whisper_backend} backend)"))
    if getattr(args, "diarize", False):
        hint = f", {args.num_speakers} speakers" if getattr(args, "num_speakers", None) else ""
        lines.append(row("diarize", f"pyannote{hint}"))

    translator = args.translator
    model = getattr(args, f"{translator}_model", None)
    detail = f"{translator}{f' {model}' if model else ''} → {args.target_lang}"
    if translator in LLM_PROVIDERS:
        rate = getattr(args, "speech_rate_used", None) or args.speech_rate
        learnt = "" if getattr(args, "speech_rate_given", True) or rate == args.speech_rate \
            else f", learnt from {args.tts}'s dubs"
        detail += (f"  (batches of {args.llm_batch_size}, "
                   f"~{rate:g} chars/s length budget{learnt})")
    lines.append(row("translate", detail))
    if getattr(args, "glossary_terms", None):
        lines.append(row("", f"keeps {len(args.glossary_terms)} glossary terms as they are"))
    if getattr(args, "fallback_translator", None):
        lines.append(row("", f"falls back to {args.fallback_translator} if it fails"))
    if getattr(args, "translation_prompt", None):
        lines.append(row("", f"style: {args.translation_prompt[:58]}"))

    if args.subtitles_only:
        lines.append(row("speak", "skipped (--subtitles-only)"))
    else:
        speak = args.tts
        if args.tts == "openai":
            speak += f" {args.openai_tts_model} / voice {args.openai_voice}"
        elif args.tts == "gemini":
            speak += f" {args.gemini_tts_model} / voice {args.gemini_voice}"
        elif args.tts in CLONING_TTS:
            speak += f"  (voice sample: {args.voice_sample or 'auto-extracted from the video'})"
        piper_voice = _piper_voice(args.target_lang) if args.tts == "piper" else None
        if piper_voice:
            locale, speaker, quality, licence = piper_voice
            speak += f" {locale}-{speaker}-{quality}  ({licence})"
        lines.append(row("speak", speak))
        server = getattr(args, "openai_tts_base_url", None) if args.tts == "openai" else None
        if server:
            lines.append(row("", f"via {server}, language {args.target_lang[:2].lower()}"))
        if piper_voice and _piper_licence_note(licence):
            warn = "⚠️  " if _piper_licence_is_restricted(licence) else ""
            lines.append(row("", f"{warn}{_piper_licence_note(licence)} — see NOTICE.md"))
        if args.tts == "openai" and (getattr(args, "openai_tts_instructions", "") or "").strip():
            lines.append(row("", f"style: {args.openai_tts_instructions[:58]}"))
        if args.tts == "voxcpm":
            low, high = VOXCPM_CPU_RTF
            lines.append(row("", f"⚠️  made for an NVIDIA GPU: on a laptop CPU each line takes "
                                 f"{low}–{high}× its length"))
        if getattr(args, "separate", False):
            lines.append(row("separate", "Demucs: Whisper and cloning get the speech alone, "
                                         "the dub keeps the music and effects"))
            if not getattr(args, "no_duck", False):
                lines.append(row("", f"lowered where the dub speaks, to stay "
                                     f"{DUCK_MARGIN_DB:g} dB under it"))
            lines.append(row("", "⚠️  the licence of its weights is unclear — see NOTICE.md"))

    if args.quality_gate:
        lines.append(row("quality gate", f"on (scored with {args.gate_model})"))

    lines.append(row("workspace", str(work_dir)))
    if reusable:
        lines.append(row("", f"reuses {len(reusable)} cached step(s): {', '.join(reusable)}"))
    lines.append(row("output", str(output_file)))

    if blockers:
        lines.append("")
        for problem in blockers:
            lines.append(f"   ⚠️  would fail: {problem}")
        lines += ["", "   Nothing was written, and this run would not start."]
    else:
        lines += ["", "   Nothing was written. Drop --dry-run to start."]
    return lines


def create_silence_wav(duration_seconds: float, output_file: str, sample_rate: int = 22050):
    try:
        num_samples = int(duration_seconds * sample_rate)
        silence = np.zeros(num_samples, dtype=np.float32)
        sf.write(output_file, silence, sample_rate, subtype='PCM_16')
        return True
    except Exception as e:
        _LOG.error(f"Failed to create silence: {e}")
        return False


def _piper_voice(lang_code: str) -> Optional[Tuple[str, str, str, str]]:
    """The (locale, voice, quality, licence) Piper voice mapped to a target language, or None.
    Takes a bare or a regional code ("pt", "pt-BR", "pt_BR"). Pure."""
    base = (lang_code or "").replace("_", "-").split("-")[0].lower()
    return PIPER_VOICES.get(base)


def _piper_licence_note(licence: str) -> Optional[str]:
    """What a Piper voice's licence asks of a commercial user, or None when it asks nothing.
    An unrecognised licence is treated as unknown. Pure."""
    return {
        "credit": "commercial use is allowed if you credit the voice",
        "no": "not for commercial use",
        "unknown": "licence unknown, so not cleared for commercial use",
    }.get(PIPER_LICENCE_USE.get(licence, "unknown"))


def _piper_licence_is_restricted(licence: str) -> bool:
    """True when a Piper voice's licence rules out commercial use or doesn't say. Pure."""
    return PIPER_LICENCE_USE.get(licence, "unknown") in ("no", "unknown")


def _piper_model_name(locale: str, voice: str, quality: str) -> str:
    return f"{locale}-{voice}-{quality}.onnx"


def _piper_model_url(locale: str, voice: str, quality: str) -> str:
    """Where rhasspy/piper-voices keeps a voice's model; its config is this URL plus `.json`."""
    family = locale.split("_")[0]
    return (f"{PIPER_VOICES_URL}/{family}/{locale}/{voice}/{quality}/"
            f"{_piper_model_name(locale, voice, quality)}")


def _download_file(url: str, dest: Path) -> None:
    """Fetch `url` into `dest` atomically: written to a .part file and renamed only once the
    transfer completes, so an interrupted download never leaves a truncated model behind."""
    part = dest.with_name(dest.name + ".part")
    try:
        with urllib.request.urlopen(url, timeout=60) as resp, part.open("wb") as out:
            shutil.copyfileobj(resp, out)
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)


def download_piper_model(lang_code: str, models_dir: Path) -> Optional[Path]:
    """The Piper model for `lang_code`, fetched with its .json config from rhasspy/piper-voices
    into `models_dir` on first use. A model already on disk is used as-is, so once a voice has
    been downloaded the run is fully offline.

    None — with the reason logged — when no voice is mapped for the language or the download
    fails. It never substitutes another language's voice: that speaks the dub in the wrong
    language (what this replaced did for every language but Russian).

    The voice's licence is logged either way, as a warning when it isn't cleared for
    commercial use."""
    voice = _piper_voice(lang_code)
    if voice is None:
        _LOG.error(f"❌ No Piper voice is mapped for '{lang_code}'. Add one to PIPER_VOICES "
                   "(https://huggingface.co/rhasspy/piper-voices) or choose another --tts.")
        return None
    locale, speaker, quality, licence = voice
    name = _piper_model_name(locale, speaker, quality)
    note = _piper_licence_note(licence)
    if _piper_licence_is_restricted(licence):
        _LOG.warning(f"⚠️  Piper voice {name} ({licence}): {note} — "
                     "see NOTICE.md, \"Piper voices\"")
    else:
        _LOG.info(f"📜 Piper voice {name} ({licence}){f': {note}' if note else ''}")
    model = models_dir / name
    config = models_dir / f"{name}.json"
    if model.exists() and config.exists():
        _LOG.info(f"✓ Piper voice on disk: {name}")
        return model
    url = _piper_model_url(locale, speaker, quality)
    try:
        models_dir.mkdir(parents=True, exist_ok=True)
        for src, dest in ((f"{url}.json", config), (url, model)):
            if not dest.exists():
                _LOG.info(f"⬇️  Downloading Piper voice {dest.name} (first use only)")
                _download_file(src, dest)
    except Exception as e:
        _LOG.error(f"❌ Could not download the Piper voice {name}: {e}")
        _LOG.error(f"👉 Put both files in {models_dir} and run again:")
        _LOG.error(f"   {url}")
        _LOG.error(f"   {url}.json")
        return None
    return model


def _resolve_piper_model(name: str) -> Optional[str]:
    """Resolve a --speaker-voices Piper value to a model file: an existing path, or a name looked
    up under ~/.piper_models (a `.onnx` suffix is added when missing). None when it can't be found —
    unlike the default voice, a per-speaker voice isn't fetched for you, so it must be on disk."""
    if Path(name).exists():
        return name
    base = Path.home() / ".piper_models"
    for cand in (base / name, base / f"{name}.onnx"):
        if cand.exists():
            return str(cand)
    return None


def _find_piper() -> Optional[str]:
    """The Piper binary. The one installed beside this Python comes first: `voxa-dub[piper]` put
    it there, at the version Voxa runs, and in a pipx or uv install it isn't on PATH, where a
    `piper` may be another install's, or not Piper at all (GNOME's mouse settings app is
    /usr/bin/piper). Then PATH. On Windows the file is piper.exe."""
    folders = [Path(sys.executable).parent]
    scripts = sysconfig.get_path("scripts")          # a global Windows Python keeps it apart
    if scripts and Path(scripts) not in folders:
        folders.append(Path(scripts))
    for folder in folders:
        for name in ("piper", "piper.exe"):
            candidate = folder / name
            if candidate.exists():
                return str(candidate)
    return shutil.which("piper")


async def generate_piper(subs, model_path: Path, concat_list: list, temp_files: list,
                         work_dir: Path, enable_stretch: bool, lang_code: str = "",
                         quality_gate: bool = False, asr_model=None,
                         media_ms: Optional[float] = None,
                         speaker_models: Optional[Dict[str, str]] = None):
    """Offline speech via the Piper binary. Timeline, placement and scoring come from
    synthesize_timeline; this only turns one line of text into one WAV. With speaker_models
    (from --diarize + --speaker-voices) each segment is spoken by its own speaker's Piper model."""
    piper_cmd = _find_piper()
    if not piper_cmd:
        _LOG.error("❌ Piper command not found!")
        return

    _LOG.info(f"🎙️ Using Piper binary: {piper_cmd}")
    _LOG.info(f"📂 Model path: {model_path}")
    sample_rate = 22050

    def _render(i, text, final_file, target_duration):
        raw_file = work_dir / f"piper_raw_{i}.wav"
        model = speaker_models.get(getattr(subs[i], "speaker", None), model_path) \
            if speaker_models else model_path
        cmd = [piper_cmd, "--model", str(model), "--output_file", str(raw_file)]
        process = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        _, stderr = process.communicate(input=text.encode("utf-8"))
        if not _has_content(raw_file, 1000):
            _LOG.warning(f"Piper produced no audio for segment {i}: {text[:40]} "
                            f"({stderr.decode(errors='replace')[:100]})")
            return False
        temp_files.append(str(raw_file))
        return _prepare_clip(raw_file, final_file, sample_rate)

    await synthesize_timeline(
        subs, engine="piper", prefix="piper", sample_rate=sample_rate, work_dir=work_dir,
        concat_list=concat_list, temp_files=temp_files, render=_render,
        text_of=lambda s: normalize_tts_text(s.text).replace('"', "").replace("'", ""),
        desc="Piper Synthesis", unit="phrase",
        quality_gate=quality_gate, asr_model=asr_model, gate_lang=lang_code or None,
        media_ms=media_ms, enable_stretch=enable_stretch)


# The voice an English dub speaks with when Edge's list can't be had.
EDGE_FALLBACK_VOICE = "en-US-ChristopherNeural"


def _is_english(lang_code: str) -> bool:
    return lang_code.lower()[:2] == "en"


async def _edge_voices_for(lang_code: str) -> List[Dict]:
    """Edge's voices for a language: those of its exact locale, else any of the language.

    Without Edge's list an English dub still has EDGE_FALLBACK_VOICE. Any other would be read
    by that English voice, accent and all, and still end "done", so it stops here instead and
    says why: running it again keeps what's done and asks again."""
    try:
        voices = await edge_voice_list()
    except Exception as exc:
        if _is_english(lang_code):
            _LOG.warning(f"⚠️  Edge's list of voices couldn't be had ({exc}); "
                         f"speaking with {EDGE_FALLBACK_VOICE}")
            return []
        raise TTSError(
            f"❌ Edge's list of voices couldn't be had ({exc}), so there's no '{lang_code}' "
            f"voice to speak with. Run it again (what's done is kept), or name one with "
            f"--edge-voice.") from exc
    exact = [v for v in voices if v["Locale"] == lang_code]
    return exact or [v for v in voices if v["Locale"].startswith(lang_code[:2])]


def _edge_fallback(lang_code: str) -> str:
    if not _is_english(lang_code):
        _LOG.warning(f"⚠️  Edge has no voice for '{lang_code}'; speaking with "
                     f"{EDGE_FALLBACK_VOICE}, in English")
    return EDGE_FALLBACK_VOICE


async def get_edge_voice(lang_code: str, emotion: Optional[str] = None) -> Tuple[str, bool]:
    """The Edge voice to speak `lang_code` with, one with speaking styles if there is one, and
    whether it has them. Raises TTSError when the list can't be had (see _edge_voices_for)."""
    suitable = await _edge_voices_for(lang_code)
    for voice in suitable:
        if voice.get("StyleList"):
            return voice["Name"], True
    if suitable:
        return suitable[0]["Name"], False
    return _edge_fallback(lang_code), False


async def get_edge_voices(lang_code: str) -> List[str]:
    """Distinct Edge voice names for a language (style-capable ones first), so different
    speakers can get different voices under --diarize. Returns at least one name."""
    suitable = await _edge_voices_for(lang_code)
    styled = [v["Name"] for v in suitable if v.get("StyleList")]
    plain = [v["Name"] for v in suitable if not v.get("StyleList")]
    return list(dict.fromkeys(styled + plain)) or [_edge_fallback(lang_code)]


# ── Voices to choose from ─────────────────────────────────────────────────────
_EDGE_VOICES: Optional[List[Dict]] = None

# A line to hear a voice say, in its own language (English for the others).
SAMPLE_LINES = {
    "en": "Hello! This is how my voice sounds.",
    "az": "Salam! Mənim səsim belə səslənir.",
    "tr": "Merhaba! Sesim böyle duyuluyor.",
    "ru": "Здравствуйте! Вот так звучит мой голос.",
    "de": "Hallo! So klingt meine Stimme.",
    "fr": "Bonjour ! Voici comment sonne ma voix.",
    "es": "¡Hola! Así suena mi voz.",
    "it": "Ciao! Ecco come suona la mia voce.",
    "pt": "Olá! É assim que a minha voz soa.",
    "ar": "مرحبًا! هكذا يبدو صوتي.",
    "zh": "你好！这就是我的声音。",
    "ja": "こんにちは！これが私の声です。",
}


# Microsoft's list of voices now and then answers 503 for a moment: it is asked up to this many
# times, waiting this many seconds longer before each new try.
EDGE_LIST_TRIES = 3
EDGE_LIST_WAIT = 2.0


async def edge_voice_list() -> List[Dict]:
    """Edge's voices, as Microsoft lists them (about 300), asked once per process, and again
    while it doesn't answer, up to EDGE_LIST_TRIES times."""
    global _EDGE_VOICES
    if _EDGE_VOICES is None:
        if edge_tts is None:
            raise RuntimeError("edge-tts isn't installed")
        for attempt in range(1, EDGE_LIST_TRIES + 1):
            try:
                _EDGE_VOICES = list((await edge_tts.VoicesManager.create()).voices)
                break
            except Exception as exc:
                if attempt == EDGE_LIST_TRIES:
                    raise
                _LOG.warning(f"⚠️  Edge's list of voices didn't come ({exc}); asking again")
                await asyncio.sleep(EDGE_LIST_WAIT * attempt)
    return _EDGE_VOICES


def _piper_installed() -> List[str]:
    base = Path.home() / ".piper_models"
    return sorted(p.stem for p in base.glob("*.onnx")) if base.is_dir() else []


async def voice_catalogue(engine: str, lang: str) -> List[Dict]:
    """The voices `engine` offers for `lang`, to choose from: each with the id --edge-voice and
    --speaker-voices take, a label and what is known of it. Edge's come from Microsoft's list;
    Piper's are the voice Voxa maps to the language and the models in ~/.piper_models for it;
    Gemini's are its prebuilt voices, each of which speaks every language. Other engines have
    no list (OpenAI's voices are fixed; the cloning engines copy a voice)."""
    base = lang.lower().split("-")[0]
    if engine == "edge":
        voices = [{"id": v["ShortName"],
                   "label": v["ShortName"].split("-", 2)[-1].replace("Neural", ""),
                   "gender": (v.get("Gender") or "").lower() or None,
                   "locale": v["Locale"], "styles": bool(v.get("StyleList"))}
                  for v in await edge_voice_list()
                  if v["Locale"].lower().split("-")[0] == base]
        return sorted(voices, key=lambda v: (v["locale"], v["label"]))
    if engine == "piper":
        installed = _piper_installed()
        ids = []
        if base in PIPER_VOICES:
            locale, name, quality, _ = PIPER_VOICES[base]
            ids.append(f"{locale}-{name}-{quality}")
        ids += [m for m in installed if m.split("_")[0].lower() == base and m not in ids]
        return [{"id": m, "label": m.split("-")[1] if m.count("-") >= 2 else m,
                 "locale": m.split("-")[0].replace("_", "-"), "installed": m in installed}
                for m in ids]
    if engine == "gemini":
        # Each of Gemini's voices speaks every language the model does.
        return [{"id": name, "label": name, "style": style}
                for name, style in sorted(GEMINI_VOICES.items())]
    return []


async def speak_sample(engine: str, voice: str, text: str, out: Path) -> None:
    """`text` spoken by one voice into `out`, to hear it before choosing it: Edge (online,
    an .mp3) or an installed Piper model (a .wav). Not the cloning engines, which load a model
    of several GB first, nor OpenAI, which bills each line. Raises ValueError when it can't."""
    if engine == "edge":
        if edge_tts is None:
            raise ValueError("edge-tts isn't installed")
        await edge_tts.Communicate(text, voice).save(str(out))
    elif engine == "piper":
        model, piper = _resolve_piper_model(voice), _find_piper()
        if not model or not piper:
            raise ValueError(f"Piper or its {voice} model isn't installed")
        subprocess.run([piper, "--model", model, "--output_file", str(out)],
                       input=text.encode("utf-8"), capture_output=True, check=True)
    else:
        raise ValueError(f"{engine} voices can't be listened to before a dub")
    if not _has_content(out, 100):
        raise ValueError(f"{engine} said nothing in {voice}")


def format_timestamp(seconds: float) -> str:
    td = timedelta(seconds=seconds)
    hours = td.seconds // 3600
    minutes = (td.seconds % 3600) // 60
    secs = td.seconds % 60
    millis = td.microseconds // 1000
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


# ── SRT reading ─────────────────────────────────────────────────────────────
# Voxa writes its own SRT (see format_timestamp above) and reads it back before
# synthesis. That round-trip used to pull in `pysrt`, whose GPL-3.0 license is
# incompatible with shipping this MIT project as a bundled artifact. The parser
# below covers the SubRip subset Voxa produces, plus the common variations found
# in externally supplied files (BOM, CRLF, missing index line, multi-line text).

class SubTime(NamedTuple):
    """SubRip timestamp, exposing the same fields the TTS engines already read."""
    hours: int
    minutes: int
    seconds: int
    milliseconds: int


class Subtitle(NamedTuple):
    index: int
    start: SubTime
    end: SubTime
    text: str
    speaker: Optional[str] = None   # set only when --diarize tags who is speaking


_SRT_TIME_RE = re.compile(r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})")


def _parse_srt_time(value: str) -> Optional[SubTime]:
    m = _SRT_TIME_RE.search(value)
    if not m:
        return None
    h, mnt, sec, frac = m.groups()
    return SubTime(int(h), int(mnt), int(sec), int(frac.ljust(3, "0")))


def read_srt(path) -> List[Subtitle]:
    """Parse an SRT file into Subtitle records. Blocks that carry no usable timestamp
    are skipped rather than raising, so one malformed cue cannot abort a whole dub."""
    raw = Path(path).read_text(encoding="utf-8-sig")
    subs: List[Subtitle] = []
    for block in re.split(r"\r?\n[ \t]*\r?\n", raw.strip()):
        lines = [ln.rstrip("\r") for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        cursor = 0
        index = len(subs) + 1
        if lines[0].strip().isdigit() and len(lines) > 1 and "-->" in lines[1]:
            index = int(lines[0].strip())
            cursor = 1
        if cursor >= len(lines) or "-->" not in lines[cursor]:
            continue
        left, _, right = lines[cursor].partition("-->")
        start, end = _parse_srt_time(left), _parse_srt_time(right)
        if start is None or end is None:
            continue
        text = "\n".join(lines[cursor + 1:]).strip()
        subs.append(Subtitle(index, start, end, text))
    return subs


def _segments_from_srt(path: str) -> List[Dict]:
    """Read an external SRT into the transcription segment format ({start, end, text} in
    seconds), so provided subtitles can stand in for Whisper and skip transcription entirely.
    Multi-line cues collapse to a single spoken line; empty cues are dropped."""
    segments: List[Dict] = []
    for s in read_srt(path):
        text = " ".join(s.text.split())
        if not text:
            continue
        segments.append({"start": _sub_start_ms(s) / 1000.0,
                         "end": _sub_end_ms(s) / 1000.0,
                         "text": text})
    return segments


# ── Subtitles to read on screen ──────────────────────────────────────────────
CAPTION_WIDTH = 42        # characters a subtitle line holds (the usual style guides' limit)
CAPTION_LINES = 2
_CLAUSE_END = re.compile(r"(?<=[.!?…;:,])\s+|(?<=[。！？；，、])")
# What a "hard" subtitle looks like: a thin outline instead of a shadow, a little off the edge.
CAPTION_STYLE = "Outline=1.2,Shadow=0,MarginV=22"
# MP4 names a track's language in ISO 639-2 (three letters).
_ISO639_2 = {"az": "aze", "tr": "tur", "ru": "rus", "en": "eng", "de": "deu", "fr": "fra",
             "es": "spa", "it": "ita", "pt": "por", "ar": "ara", "zh": "zho", "ja": "jpn",
             "ko": "kor", "uk": "ukr", "pl": "pol", "nl": "nld", "hi": "hin", "vi": "vie",
             "fa": "fas", "ka": "kat", "kk": "kaz", "uz": "uzb", "he": "heb", "id": "ind"}


def _wrap_caption(text: str, width: int) -> str:
    """A caption on two lines when it's longer than one holds, broken at the space nearest its
    middle (or at the middle, in a script written without spaces)."""
    if len(text) <= width:
        return text
    middle = len(text) // 2
    if " " not in text:
        return text[:middle] + "\n" + text[middle:]
    cut = min((i for i, c in enumerate(text) if c == " "), key=lambda i: abs(i - middle))
    return text[:cut] + "\n" + text[cut + 1:]


def _caption_chunks(text: str, limit: int) -> List[str]:
    """`text` in pieces of at most `limit` characters: cut at the ends of clauses where it can,
    between words where a clause is longer than that."""
    sep = " " if " " in text else ""
    units: List[str] = []
    for clause in (c.strip() for c in _CLAUSE_END.split(text)):
        if not clause:
            continue
        if len(clause) <= limit:
            units.append(clause)
            continue
        part = ""
        for token in (clause.split(" ") if sep else list(clause)):
            joined = f"{part}{sep}{token}" if part else token
            if len(joined) > limit and part:
                units.append(part)
                part = token
            else:
                part = joined
        if part:
            units.append(part)
    chunks: List[str] = []
    current = ""
    for unit in units:
        joined = f"{current}{sep}{unit}" if current else unit
        if len(joined) > limit and current:
            chunks.append(current)
            current = unit
        else:
            current = joined
    if current:
        chunks.append(current)
    return chunks


def caption_cues(segments: Sequence[Dict], width: int = CAPTION_WIDTH,
                 lines: int = CAPTION_LINES) -> List[Tuple[float, float, str]]:
    """Subtitles to read on screen, from the translated lines. A line runs up to ten seconds,
    too much to read at once, so each is cut into captions of at most `lines` lines of about
    `width` characters (half that in a script written without spaces, whose characters are
    wider), at clause ends where it can; each stays up for its share of the line's time. Pure."""
    cues: List[Tuple[float, float, str]] = []
    for seg in segments:
        text = " ".join(str(seg.get("text") or "").split())
        if not text:
            continue
        start, end = float(seg["start"]), float(seg["end"])
        w = width if " " in text else max(8, width // 2)
        chunks = _caption_chunks(text, w * lines)
        total = sum(len(c) for c in chunks)
        at = start
        for i, chunk in enumerate(chunks):
            stop = end if i == len(chunks) - 1 else at + (end - start) * len(chunk) / total
            cues.append((round(at, 3), round(stop, 3), _wrap_caption(chunk, w)))
            at = stop
    return cues


def write_srt(cues: Sequence[Tuple[float, float, str]], path: Path) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for i, (start, end, text) in enumerate(cues, 1):
            f.write(f"{i}\n{format_timestamp(start)} --> {format_timestamp(end)}\n{text}\n\n")


def put_subtitles(video: Path, captions: Path, out: Path, mode: str, lang: str,
                  audio: str = "copy") -> None:
    """The captions in a video, written to `out` (which may be `video` itself): "soft", a
    track players can turn on and off, copied in a moment; or "hard", drawn onto the picture
    for players and sites that show no tracks, which encodes the video again. `audio` "aac"
    re-encodes a source's own sound, which an MP4 may not take as it is. Raises FFmpegError."""
    tmp = out.with_name(f"{out.stem}.subtitles{out.suffix}")
    keep_audio = ["-c:a", "copy"] if audio == "copy" else ["-c:a", "aac", "-b:a", "192k"]
    if mode == "soft":
        cmd = ["ffmpeg", "-y", "-i", str(video), "-i", str(captions),
               "-map", "0:v:0", "-map", "0:a?", "-map", "1:s", "-c:v", "copy", *keep_audio,
               "-c:s", "mov_text"]
        code = _ISO639_2.get(lang[:2].lower())
        if code:
            cmd += ["-metadata:s:s:0", f"language={code}"]
        run_ffmpeg([*cmd, str(tmp)], "Adding the subtitle track")
    else:
        # The filter reads a path in a syntax of its own, where a drive letter's colon needs
        # escaping: run beside the captions and name them alone.
        run_ffmpeg(["ffmpeg", "-y", "-i", str(Path(video).resolve()), "-map", "0:v:0",
                    "-map", "0:a?", "-vf",
                    f"subtitles={captions.name}:force_style='{CAPTION_STYLE}'",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-pix_fmt", "yuv420p", *keep_audio, str(tmp.resolve())],
                   "Drawing the subtitles onto the video", cwd=captions.parent)
    os.replace(tmp, out)


PREVIEW_SECONDS = 20          # --preview without a length
PREVIEW_RANGE = (5, 120)


def preview_clip(video_path: Path, seconds: int) -> Path:
    """The first `seconds` of the video as a clip of its own, <stem>.preview<N>s<ext> in the
    working directory, which then has a work dir and an output of its own. Copied, not
    re-encoded, so it takes a moment and keeps the source's container. Kept between runs (cut
    again only when the source is newer), so trying other voices on it reuses its
    transcription."""
    clip = Path.cwd() / f"{video_path.stem}.preview{seconds}s{video_path.suffix}"
    if not clip.exists() or clip.stat().st_mtime < video_path.stat().st_mtime:
        subprocess.run(["ffmpeg", "-y", "-i", str(video_path), "-t", str(seconds),
                        "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy",
                        "-avoid_negative_ts", "make_zero", str(clip)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
    return clip


def _within(segments: List[Dict], seconds: Optional[float]) -> List[Dict]:
    """The lines that start inside the first `seconds` (a preview), cut to end there too."""
    if not seconds:
        return segments
    return [{**s, "end": min(float(s["end"]), float(seconds))}
            for s in segments if float(s["start"]) < seconds]


def _within_length(duration: Optional[float], seconds: Optional[int]) -> Optional[float]:
    """How much of a video a run dubs: all of it, or the first `seconds` of a preview."""
    return min(duration, float(seconds)) if duration and seconds else duration


def load_translation(path) -> List[Dict]:
    """The translated lines given with --translation, in place of translating: an .srt, or a
    JSON list of {start, end, text[, speaker]} with times in seconds, the way
    <video>_work/translated.json holds them. A line with no text stays silent. Raises
    ValueError saying what is wrong with the file."""
    path = Path(path)
    if path.suffix.lower() == ".srt":
        lines = [{"text": " ".join(s.text.split()), "start": _sub_start_ms(s) / 1000.0,
                  "end": _sub_end_ms(s) / 1000.0} for s in read_srt(path)]
    else:
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as e:
            raise ValueError(f"it isn't JSON ({e})") from None
        if not isinstance(data, list):
            raise ValueError("it should be a JSON list of lines")
        lines = []
        for n, item in enumerate(data, 1):
            if not isinstance(item, dict):
                raise ValueError(f"line {n} isn't an object")
            try:
                start, end = float(item["start"]), float(item["end"])
            except (KeyError, TypeError, ValueError):
                raise ValueError(f"line {n} needs a start and an end, in seconds") from None
            if not 0 <= start <= end:
                raise ValueError(f"line {n} ends before it starts")
            text = item.get("text") or ""
            if not isinstance(text, str):
                raise ValueError(f"line {n}: its text should be a string")
            line = {"text": " ".join(text.split()), "start": start, "end": end}
            if item.get("speaker") is not None:
                line["speaker"] = str(item["speaker"])
            lines.append(line)
    if not any(line["text"] for line in lines):
        raise ValueError("it has no line to speak")
    return lines


def _read_json_list(path: Path) -> Optional[list]:
    """A JSON list kept in the work dir, or None when it is missing or unreadable."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, list) else None


def _spoken_line(sub) -> list:
    """What a line's speech was made from: its timing, text and speaker. A clip is made again
    when any of them changes."""
    return [_sub_start_ms(sub), _sub_end_ms(sub), " ".join(str(sub.text).split()),
            getattr(sub, "speaker", None)]


def _line_files(work_dir: Path, i: int) -> List[Path]:
    """Every file an engine keeps for line i: the placed clip (<engine>_fin_<i>.wav) and what
    it was made from, which the engines reuse when present (Edge's edge_raw_<i>.mp3 and
    edge_cnv_<i>.wav, Piper's, OpenAI's, Chatterbox's and VoxCPM2's <engine>_raw_<i>.wav,
    XTTS's chunks and the quality gate's retakes)."""
    name = re.compile(rf"[a-z]+_(?:raw|cnv|fin|rawcand|fincand)_{i}(?:_\d+)?\.(?:wav|mp3)")
    return [p for p in work_dir.glob(f"*_{i}*") if name.fullmatch(p.name)]


def _drop_changed_clips(work_dir: Path, voiced: list, spoken: list) -> int:
    """Delete what each line whose text, timing or speaker differs from what it was voiced
    from was made of, so the engine speaks it again, and keep the other lines' clips.
    Returns how many lines with something to say changed."""
    changed = 0
    for i, line in enumerate(spoken):
        if i < len(voiced) and voiced[i] == line:
            continue
        for path in _line_files(work_dir, i):
            _safe_unlink(path)
        changed += 1 if line[2] else 0
    if changed:
        # OpenAI speech keeps a delivery hint per line, inferred from the old text.
        _safe_unlink(work_dir / "deliveries.json")
    return changed


def _write_line_srt(segments: List[Dict], path: Path) -> None:
    """The SRT the speech is made from: one cue per translated line."""
    with open(path, "w", encoding="utf-8") as f:
        for i, seg in enumerate(segments):
            f.write(f"{i + 1}\n")
            f.write(f"{format_timestamp(seg['start'])} --> {format_timestamp(seg['end'])}\n")
            f.write(f"{seg['text']}\n\n")


def _keep_shortened(shortened: Dict[int, str], subs, translated_segments: List[Dict],
                    spoken: list) -> int:
    """Put the lines placement had said in fewer words (_TimingRun.shortened, by index into
    subs) into the translation, found by their start, and into the record of what each line
    was voiced from, so the subtitles show what is said and the next run keeps those clips.
    Returns how many lines it changed. Pure apart from mutating its arguments."""
    changed = 0
    for i, text in shortened.items():
        start = _sub_start_ms(subs[i])
        for seg in translated_segments:
            if abs(round(seg["start"] * 1000) - start) <= 2:
                seg["text"] = text
                spoken[i] = _spoken_line(_with_text(subs[i], text))
                changed += 1
                break
    return changed


def _seconds_to_subtime(sec: float) -> SubTime:
    """Seconds -> SubTime, so diarized translated segments can be turned into Subtitle records
    that carry a speaker (the SRT round-trip would drop it)."""
    ms = max(0, int(round(sec * 1000)))
    return SubTime(ms // 3600000, (ms % 3600000) // 60000, (ms % 60000) // 1000, ms % 1000)


def assign_speaker_voices(speakers: Sequence[Optional[str]],
                          voice_pool: Sequence[str]) -> Dict[str, str]:
    """Map each distinct speaker to a voice from the pool, in first-appearance order, cycling
    the pool when there are more speakers than voices. Deterministic — the same input always
    yields the same mapping. Pure (the testable core of per-speaker voice assignment)."""
    order: List[str] = []
    for s in speakers:
        if s is not None and s not in order:
            order.append(s)
    if not voice_pool:
        return {}
    return {spk: voice_pool[i % len(voice_pool)] for i, spk in enumerate(order)}


def _parse_speaker_voices(spec: Optional[str]) -> Dict[str, str]:
    """Parse a --speaker-voices spec ('SPEAKER_00=voice_a, SPEAKER_01=voice_b') into a mapping.
    Whitespace-tolerant; malformed pairs are skipped. Lets an operator pin a specific voice per
    speaker — the only way to get per-speaker Piper, whose pool is one voice per language. Pure."""
    out: Dict[str, str] = {}
    for pair in (spec or "").split(","):
        if "=" in pair:
            k, v = pair.split("=", 1)
            if k.strip() and v.strip():
                out[k.strip()] = v.strip()
    return out


def _resolve_speaker_voices(speakers: Sequence[Optional[str]], voice_pool: Sequence[str],
                            configured: Optional[Dict[str, str]]) -> Dict[str, str]:
    """Per-speaker voices: the automatic pool assignment first, then any explicit --speaker-voices
    entries laid on top (configured names win; unlisted speakers keep the auto voice). Pure."""
    mapping = assign_speaker_voices(speakers, voice_pool)
    for spk, voice in (configured or {}).items():
        mapping[spk] = voice
    return mapping


_EMOTION_WORDS = {
    'angry': ['angry', 'hate', 'terrible', 'worst', 'stupid', 'damn', 'hell'],
    'sad': ['sad', 'unfortunately', 'sorry', 'tragic', 'died', 'death', 'crying'],
    'excited': ['wow', 'amazing', 'awesome', 'fantastic', 'incredible', 'wonderful'],
    'cheerful': ['great', 'good', 'nice', 'happy', 'excellent'],
    'terrified': ['scared', 'terrified', 'afraid', 'panic', 'scream'],
    'whispering': ['whisper', 'quietly', 'secret', 'shh'],
    'friendly': ['hello', 'hi', 'welcome', 'thanks', 'thank you', 'please'],
    'hopeful': ['hope', 'maybe', 'perhaps', 'possibly', 'wish'],
}

# Matched on word boundaries. A plain substring test made "hello" angry (it contains
# "hell"), "whatever" angry ("hate"), and "this" friendly ("hi").
_EMOTION_PATTERNS = {
    emotion: re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b")
    for emotion, words in _EMOTION_WORDS.items()
}


def detect_emotion(text: str) -> Optional[str]:
    """Guess a delivery style from keywords. Used only by the edge engine's voice styles
    (--detect-emotion); OpenAI TTS uses infer_delivery / infer_delivery_llm instead."""
    text_lower = text.lower()

    def has(emotion: str) -> bool:
        return _EMOTION_PATTERNS[emotion].search(text_lower) is not None

    if has('angry'):
        return 'angry'
    if has('sad'):
        return 'sad'
    exclamation_count = text.count('!')
    if exclamation_count >= 2 or has('excited'):
        return 'excited'
    elif exclamation_count == 1 or has('cheerful'):
        return 'cheerful'
    if has('terrified'):
        return 'terrified'
    if text.isupper() and len(text) > 10:
        return 'shouting'
    if has('whispering'):
        return 'whispering'
    if has('friendly'):
        return 'friendly'
    if has('hopeful'):
        return 'hopeful'
    return None


# Set when Google turns the requests away (deep-translator's TooManyRequests: Google sends the
# request to its captcha page, google.com/sorry, which it does to a whole network's address,
# from the first request on). The error a run then stops with says so.
_GOOGLE_REFUSED = False


def _google_refusal(seen: bool) -> None:
    """Note (or, at the start of a translation, forget) that Google turned requests away."""
    global _GOOGLE_REFUSED
    _GOOGLE_REFUSED = seen


def _google_refused(error: Exception) -> bool:
    """Whether a Google translation error is Google turning this network away. Pure."""
    return (type(error).__name__ == "TooManyRequests"
            or "too many requests" in str(error).lower() or "/sorry/" in str(error))


def _untranslated_reason(translator: str, target_lang: str) -> str:
    """The end of the message a run stops with when its lines came back untranslated: why, as
    far as the run knows, and what to do in the Studio or on the command line."""
    other = ("choose another translator (OpenAI, Anthropic or OpenRouter with a key, or Ollama "
             "on this computer), or set one as the fallback in Settings › Translation "
             "(--fallback-translator)")
    if translator == "google" and _GOOGLE_REFUSED:
        return (f"Google turned the requests away: it does that to some networks, asking them "
                f"for a captcha, and waiting rarely helps. To dub from this network, {other}.")
    return (f"See the {translator} warnings above, or {other}. Nothing was saved, so running "
            f"again retries it. If the video is already in '{target_lang}', there is nothing "
            f"to translate.")


TRANSLATE_BACKOFF_S = 1.0     # the first wait before asking a translator again; it doubles
GOOGLE_BLOCK_CHARS = 4500     # lines sent to Google in one request (its web endpoint takes 5000)
_sleep = time.sleep           # how a retry waits (tests replace it)

# Whisper's codes where Google's differ.
_GOOGLE_CODES = {"zh": "zh-CN", "he": "iw", "jw": "jv"}


def google_source(lang: Optional[str]) -> str:
    """The source language to give Google for a Whisper or --source-lang code: its own code
    for it, or "auto" when none is known. Pure."""
    code = (lang or "").strip()
    if not code:
        return "auto"
    if "-" in code:
        return code
    return _GOOGLE_CODES.get(code.lower(), code.lower())


def _google(source: str, target: str):
    """A Google translator from `source`, or from "auto" when Google doesn't take that code."""
    try:
        return GoogleTranslator(source=source, target=target)
    except Exception:
        return GoogleTranslator(source="auto", target=target)


def _retry_wait(attempt: int) -> None:
    """Wait before asking again: TRANSLATE_BACKOFF_S, doubling with each try, and a little
    randomness, so lines retried together don't all ask at the same moment."""
    _sleep(TRANSLATE_BACKOFF_S * (2 ** attempt) + random.uniform(0, TRANSLATE_BACKOFF_S / 2))


def translate_with_retry(text: str, target_lang: str, translator_type: str,
                         ollama_model: str, max_retries: int = 3,
                         llm_model: Optional[str] = None,
                         llm_api_key: Optional[str] = None,
                         source_lang: Optional[str] = None) -> str:
    """One line translated, asked up to max_retries times with a growing wait between tries.
    Once Google turns this network away it isn't asked again: the line goes straight to the
    other translator, as asking more only lengthens the refusal."""
    for attempt in range(max_retries):
        if attempt:
            _retry_wait(attempt - 1)
        try:
            if translator_type == "google":
                if _GOOGLE_REFUSED:
                    break
                translated = _google(google_source(source_lang), target_lang).translate(text)
                if translated and translated != text:
                    return translated
            elif translator_type == "ollama":
                translated = translate_ollama(text, target_lang, ollama_model, source_lang)
                if translated and translated != text:
                    return translated
            elif translator_type in LLM_PROVIDERS:
                translated = translate_llm(text, target_lang, translator_type,
                                           llm_model, llm_api_key)
                # Accept any non-empty result: an identical translation (e.g. proper
                # nouns/numbers) is legitimate, unlike the google/ollama echo-on-failure.
                if translated and translated.strip():
                    return translated
        except Exception as e:
            if translator_type == "google" and _google_refused(e):
                _google_refusal(True)
                break
            if attempt == max_retries - 1:
                _LOG.warning(f"Translation failed after {max_retries} attempts: {e}")
    try:
        if translator_type == "google":
            _LOG.info("Falling back to Ollama translator")
            return translate_ollama(text, target_lang, ollama_model, source_lang)
        else:
            if _GOOGLE_REFUSED:
                return text
            _LOG.info("Falling back to Google translator")
            return _google(google_source(source_lang), target_lang).translate(text)
    except Exception as e:
        _LOG.error(f"All translation methods failed for '{text[:50]}...': {e}")
        return text


def google_blocks(texts: Sequence[str], block_chars: int = GOOGLE_BLOCK_CHARS) -> List[List[int]]:
    """The lines' indices in the requests Google gets them in: consecutive lines, up to
    block_chars characters with the line breaks between them. A line longer than that goes on
    its own. Pure."""
    blocks: List[List[int]] = []
    size = 0
    for i, text in enumerate(texts):
        length = len(text) + 1
        if blocks and size + length <= block_chars:
            blocks[-1].append(i)
            size += length
        else:
            blocks.append([i])
            size = length
    return blocks


def _google_block(lines: Sequence[str], target_lang: str, source: str,
                  max_retries: int = 3) -> Optional[List[str]]:
    """Lines translated in one Google request, one per line break, or None when Google failed
    or answered with a different number of lines."""
    joined = "\n".join(" ".join(line.split()) for line in lines)
    for attempt in range(max_retries):
        if _GOOGLE_REFUSED:
            return None
        if attempt:
            _retry_wait(attempt - 1)
        try:
            answer = _google(source, target_lang).translate(joined)
        except Exception as e:
            if _google_refused(e):
                _google_refusal(True)
                return None
            _LOG.debug(f"Google block of {len(lines)} lines failed: {e}")
            continue
        parts = [part.strip() for part in str(answer or "").split("\n") if part.strip()]
        if len(parts) == len(lines):
            return parts
        _LOG.debug(f"Google answered {len(parts)} lines for {len(lines)}; asking line by line")
        return None
    return None


def translate_google_lines(texts: Sequence[str], target_lang: str,
                           source_lang: Optional[str] = None, ollama_model: str = "llama3",
                           block_chars: int = GOOGLE_BLOCK_CHARS) -> List[str]:
    """Every line translated by Google from source_lang (else "auto"). Up to block_chars of
    consecutive lines go in one request, so Google reads each line next to its neighbours and
    is asked about twenty times less often; a block that doesn't come back line for line is
    asked line by line. A line that still fails comes back as it was, for the fallback
    translator and the untranslated check."""
    source = google_source(source_lang)
    out: List[str] = list(texts)
    for block in tqdm(google_blocks(texts, block_chars), desc="Translating", unit="block"):
        lines = [texts[i] for i in block]
        done = _google_block(lines, target_lang, source) if len(lines) > 1 else None
        if done is None:
            done = [translate_with_retry(line, target_lang, "google", ollama_model,
                                         source_lang=source_lang) for line in lines]
        for i, line in zip(block, done):
            out[i] = line
    return out


def _ollama_url(path: str) -> str:
    """Where Ollama answers: OLLAMA_HOST, as Ollama's own tools read it ("host", "host:port"
    or a URL), else localhost:11434. In a container that is how it reaches Ollama on the host
    (OLLAMA_HOST=http://host.docker.internal:11434). A wildcard is where the server listens,
    not an address to call, so it means this machine."""
    from urllib.parse import urlsplit
    host = (os.environ.get("OLLAMA_HOST") or "").strip().rstrip("/") or "localhost:11434"
    parts = urlsplit(host if "://" in host else f"http://{host}")
    name = parts.hostname or "127.0.0.1"
    if name in ("0.0.0.0", "::"):
        name = "127.0.0.1"
    try:
        port = parts.port or 11434
    except ValueError:
        port = 11434
    if ":" in name:                                   # an IPv6 literal
        name = f"[{name}]"
    return f"{parts.scheme}://{name}:{port}{path}"


def translate_ollama(text: str, target_lang: str, model_name: str,
                     source_lang: Optional[str] = None) -> str:
    url = _ollama_url("/api/generate")
    full_lang = LANG_MAP.get(target_lang.lower(), target_lang)
    source = LANG_MAP.get((source_lang or "").lower(), "") if source_lang else ""
    prompt = (
        f"Translate the following {source + ' ' if source else ''}text into {full_lang}. "
        f"Match the tone and style of the original. "
        f"{MARKS_RULE + ' ' if '⟦' in text else ''}"
        f"Output ONLY the translation without quotes or explanations.\n\n"
        f"Text: {text}"
    )
    payload = {
        "model": model_name,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.2, "top_p": 0.9, "stop": ["\n\n", "Note:", "Explanation:"]}
    }
    try:
        response = requests.post(url, json=payload, timeout=60)
        if response.status_code == 200:
            res = response.json().get('response', '').strip()
            return res.strip('"').strip("'").strip()
        return text
    except Exception as e:
        _LOG.warning(f"Ollama error: {e}")
        return text


def _ollama_chat(system: str, user: str, model: str, timeout: float = 120.0) -> str:
    """One answer from a local Ollama model to a system and a user message ("" on failure)."""
    try:
        response = requests.post(_ollama_url("/api/chat"), timeout=timeout, json={
            "model": model, "stream": False, "options": {"temperature": 0.2},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]})
        if response.status_code == 200:
            return str((response.json().get("message") or {}).get("content") or "").strip()
    except Exception as e:
        _LOG.warning(f"Ollama error: {e}")
    return ""


def _ollama_unload(model: str) -> Optional[float]:
    """Ask Ollama to free `model` now, if it has it loaded, rather than keep it in memory for
    its keep-alive (five minutes by default). Returns the GB it held, or None when nothing was
    freed: not loaded, or Ollama not reachable. Other models are left alone."""
    try:
        with urllib.request.urlopen(_ollama_url("/api/ps"), timeout=2) as r:
            loaded = json.loads(r.read()).get("models", [])
    except Exception:
        return None
    names = {model, model if ":" in model else f"{model}:latest"}
    found = next((m for m in loaded if m.get("name") in names), None)
    if found is None:
        return None
    request = urllib.request.Request(
        _ollama_url("/api/generate"), method="POST",
        data=json.dumps({"model": found["name"], "keep_alive": 0}).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as r:
            r.read()
    except Exception:
        return None
    return found.get("size", 0) / 1024 ** 3


def _free_ollama(model: Optional[str], logger) -> None:
    """Free the model Voxa translated with before a large local model loads (Demucs,
    Chatterbox, VoxCPM2): translation is over by then, and Ollama would otherwise keep it in
    memory for minutes — enough, on a 14 GB machine, to leave Demucs short."""
    freed = _ollama_unload(model) if model else None
    if freed is not None:
        logger.info(f"🧹 Freed the memory Ollama held for {model} ({freed:.1f} GB)")


# ─────────────────────────────────────────────
#  LLM translation providers (OpenAI, Anthropic, …)
# ─────────────────────────────────────────────

# Clients are cached per (api_key, base_url) rather than as one global instance:
# translation and speech may legitimately target different endpoints — for example a
# local, OpenAI-compatible TTS server — with different credentials.
_openai_clients: Dict[Tuple[str, str], object] = {}
_anthropic_client = None


def get_openai_client(api_key: Optional[str] = None, base_url: Optional[str] = None):
    """Return an OpenAI client for one endpoint, creating it on first use.

    Clients are cached per (api_key, base_url). The previous single global instance meant
    the first caller won: once translation had built a client, speech could not point at a
    different endpoint or use a different key. `base_url` targets any OpenAI-compatible
    server; such servers usually ignore the key, so one is not required in that case — and
    OPENAI_API_KEY is never sent to one: a server at `base_url` gets `api_key` or nothing.
    """
    try:
        from openai import OpenAI
    except ImportError:
        _LOG.error("❌ 'openai' package not installed. Run: pip install openai")
        return None

    url = base_url or None
    key = api_key or (None if url else os.environ.get("OPENAI_API_KEY"))
    if not key and not url:
        _LOG.error("❌ OpenAI API key not found. "
                   "Set the OPENAI_API_KEY environment variable or pass --openai_api_key")
        return None

    cache_key = (key or "", url or "")
    if cache_key in _openai_clients:
        return _openai_clients[cache_key]

    try:
        # A self-hosted endpoint still needs a non-empty key to satisfy the SDK.
        if url == DEFTROUTER_BASE_URL:
            # Don't replay paid requests on timeouts or follow redirects with subtitle data.
            from openai import DefaultHttpxClient
            client = OpenAI(api_key=key or "not-needed", base_url=url, max_retries=0,
                            http_client=DefaultHttpxClient(follow_redirects=False))
        elif url:
            client = OpenAI(api_key=key or "not-needed", base_url=url)
        else:
            client = OpenAI(api_key=key)
    except Exception as e:
        _LOG.error(f"❌ Failed to initialize OpenAI client: {e}")
        return None
    _openai_clients[cache_key] = client
    return client


def get_anthropic_client(api_key: Optional[str] = None):
    """Lazily create and cache a single Anthropic client instance."""
    global _anthropic_client
    if _anthropic_client is not None:
        return _anthropic_client
    try:
        import anthropic
    except ImportError:
        _LOG.error("❌ 'anthropic' package not installed. Run: pip install 'voxa-dub[anthropic]'")
        return None
    key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        _LOG.error("❌ Anthropic API key not found. "
                      "Set the ANTHROPIC_API_KEY environment variable or pass --anthropic_api_key")
        return None
    try:
        _anthropic_client = anthropic.Anthropic(api_key=key, max_retries=5)
    except Exception as e:
        _LOG.error(f"❌ Failed to initialize Anthropic client: {e}")
        return None
    return _anthropic_client


# ── Usage / cost tracking (per provider) ─────────────────
_llm_usage: Dict[str, Dict[str, int]] = {}

# Price table: model prefix -> ($ per 1M input tokens, $ per 1M output tokens). Extend or override
# it at runtime with --llm-prices (a JSON object, e.g. inside a --config file) since list prices
# change and vary by plan. The built-ins cover the low-cost default OpenRouter model; an unlisted
# model reports token counts only.
LLM_PRICING: Dict[str, Tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "openai/gpt-4o-mini": (0.15, 0.60),
}


def _parse_llm_prices(value) -> Dict[str, Tuple[float, float]]:
    """Normalise a --llm-prices value (a JSON string, or an object already parsed from a --config
    file) into {model_prefix: (input_per_1M, output_per_1M)}. Bad entries are skipped, not fatal."""
    if not value:
        return {}
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except Exception:
            return {}
    out: Dict[str, Tuple[float, float]] = {}
    if isinstance(value, dict):
        for k, v in value.items():
            try:
                out[str(k)] = (float(v[0]), float(v[1]))
            except Exception:
                continue
    return out


def _record_llm_usage(provider: str, input_tokens: int, output_tokens: int):
    u = _llm_usage.setdefault(provider, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
    u["calls"] += 1
    u["input_tokens"] += input_tokens or 0
    u["output_tokens"] += output_tokens or 0


def _estimate_llm_cost(model: str, input_tokens: int, output_tokens: int) -> Optional[float]:
    for prefix, (in_price, out_price) in LLM_PRICING.items():
        if model.startswith(prefix):
            return (input_tokens / 1e6) * in_price + (output_tokens / 1e6) * out_price
    return None


def log_llm_usage_summary(provider: str, model: str):
    u = _llm_usage.get(provider)
    if not u or u["calls"] == 0:
        return
    total = u["input_tokens"] + u["output_tokens"]
    cost = _estimate_llm_cost(model, u["input_tokens"], u["output_tokens"])
    cost_str = (f", est. cost ${cost:.4f}" if cost is not None
                else f" (add {model} to --llm-prices for a cost estimate)")
    _LOG.info(f"💰 {provider} usage: {u['calls']} calls, {total} tokens "
                 f"(input {u['input_tokens']}, output {u['output_tokens']}){cost_str}")


# Characters sent to a paid speech engine this run, OpenAI's or Gemini's (the free engines
# cost nothing, so only these are tracked).
_tts_usage: Dict[str, int] = {"calls": 0, "chars": 0}


def _record_tts_usage(chars: int):
    _tts_usage["calls"] += 1
    _tts_usage["chars"] += chars or 0


def log_tts_usage_summary(model: str, price_per_million: Optional[float],
                          engine: str = "OpenAI TTS"):
    """Report the characters a paid speech engine (OpenAI, Gemini) spoke and, when --tts-price
    is set, an estimated cost. Priced per 1M characters, since TTS list prices change and vary
    by model/plan."""
    if _tts_usage["calls"] == 0:
        return
    chars = _tts_usage["chars"]
    if price_per_million:
        cost_str = f", est. cost ${(chars / 1e6) * price_per_million:.4f}"
    else:
        cost_str = " (set --tts-price for a cost estimate)"
    _LOG.info(f"💰 {engine} ({model}): {_tts_usage['calls']} calls, {chars} characters{cost_str}")


# ── OpenAI request helper: param degradation + exponential backoff ──
_OPENAI_TRANSIENT = ("rate limit", "ratelimit", "429", "timeout", "timed out", "overloaded",
                     "temporarily unavailable", "503", "502", "500", "504",
                     "connection", "econnreset")
_OPENAI_PARAM_ERR = ("temperature", "response_format", "max_tokens", "max_completion_tokens",
                     "unsupported parameter", "unsupported value")


def _is_transient_error(err) -> bool:
    status = getattr(err, "status_code", None) or getattr(err, "code", None)
    if status in (429, 500, 502, 503, 504):
        return True
    s = str(err).lower()
    return any(m in s for m in _OPENAI_TRANSIENT)


def _is_param_error(err) -> bool:
    s = str(err).lower()
    return any(m in s for m in _OPENAI_PARAM_ERR)


def _openai_chat(client, messages, model: str, want_json: bool = False,
                 max_backoff_retries: int = 5, usage_provider: str = "openai") -> str:
    """One OpenAI chat completion with graceful parameter degradation and exponential
    backoff on rate-limit / 5xx errors. Records token usage under `usage_provider` (which
    differs for OpenAI-compatible gateways like OpenRouter). Raises on unrecoverable failure."""
    combos = [(True, want_json), (False, want_json)]
    if want_json:
        combos += [(True, False), (False, False)]   # drop json mode if unsupported
    seen, ordered = set(), []
    for c in combos:
        if c not in seen:
            seen.add(c)
            ordered.append(c)

    last_err = None
    for include_temp, use_json in ordered:
        backoff = 2.0
        for attempt in range(max_backoff_retries):
            try:
                kwargs = {"model": model, "messages": messages}
                if include_temp:
                    kwargs["temperature"] = 0.3
                if use_json:
                    kwargs["response_format"] = {"type": "json_object"}
                resp = client.chat.completions.create(**kwargs)
                usage = getattr(resp, "usage", None)
                _record_llm_usage(usage_provider, getattr(usage, "prompt_tokens", 0),
                                  getattr(usage, "completion_tokens", 0))
                return resp.choices[0].message.content or ""
            except Exception as e:
                last_err = e
                if _is_transient_error(e) and attempt < max_backoff_retries - 1:
                    wait = backoff + random.uniform(0, 1)
                    _LOG.warning(
                        f"OpenAI transient error (try {attempt + 1}/{max_backoff_retries}): "
                        f"{e}; retrying in {wait:.1f}s")
                    time.sleep(wait)
                    backoff = min(backoff * 2, 60)
                    continue
                break   # non-transient: decide below whether degrading can help
        # Only a rejected *parameter* is worth retrying with a reduced request. An auth
        # failure or an unknown model fails identically for every combination, so stop
        # rather than burn three more calls proving it.
        # A timeout may quote a parameter name. Require an explicit rejection before
        # sending the same subtitles to Deftrouter again.
        if (usage_provider == "deftrouter"
                and getattr(last_err, "status_code", None) not in (400, 422)):
            break
        if not _is_param_error(last_err):
            break
    raise last_err if last_err else RuntimeError("OpenAI request failed")


# ── Provider chat adapters: (system, user, model, want_json, api_key) -> text ──

def _openai_chat_text(system: str, user: str, model: str, want_json: bool,
                      api_key: Optional[str]) -> str:
    client = get_openai_client(api_key)
    if client is None:
        raise RuntimeError("OpenAI client unavailable (missing package or API key)")
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    return _openai_chat(client, messages, model, want_json=want_json)


def _anthropic_chat_text(system: str, user: str, model: str, want_json: bool,
                         api_key: Optional[str]) -> str:
    # want_json is advisory only — Claude has no JSON mode; the prompt requests JSON.
    client = get_anthropic_client(api_key)
    if client is None:
        raise RuntimeError("Anthropic client unavailable (missing package or API key)")
    # No temperature: current Claude models (Opus 4.x) reject sampling params.
    # The SDK retries 429/5xx automatically (max_retries set on the client).
    resp = client.messages.create(
        model=model,
        max_tokens=4096,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    usage = getattr(resp, "usage", None)
    _record_llm_usage("anthropic", getattr(usage, "input_tokens", 0),
                      getattr(usage, "output_tokens", 0))
    parts = [getattr(b, "text", "") for b in (resp.content or [])
             if getattr(b, "type", None) == "text"]
    return "".join(parts)


def _openrouter_chat_text(system: str, user: str, model: str, want_json: bool,
                          api_key: Optional[str]) -> str:
    # OpenRouter speaks the OpenAI protocol, so we reuse the OpenAI client and request helper
    # (backoff, JSON-mode degradation) verbatim — only the endpoint and key source differ.
    # This is the extensibility promise in practice: an OpenAI-compatible provider is one
    # adapter and one registry line, no new client and no changes to the translation pipeline.
    key = api_key or os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("OpenRouter API key not found. "
                           "Set OPENROUTER_API_KEY or pass --openrouter_api_key")
    client = get_openai_client(key, base_url=OPENROUTER_BASE_URL)
    if client is None:
        raise RuntimeError("OpenRouter client unavailable (missing 'openai' package)")
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    return _openai_chat(client, messages, model, want_json=want_json,
                        usage_provider="openrouter")


class _NoLineRetry(RuntimeError):
    """Replaying this batch line by line could charge for the same text twice."""


def _deftrouter_chat_text(system: str, user: str, model: str, want_json: bool,
                          api_key: Optional[str]) -> str:
    key = api_key or os.environ.get("DEFTROUTER_API_KEY")
    if not key:
        raise _NoLineRetry("Deftrouter API key not found. Set DEFTROUTER_API_KEY.")
    client = get_openai_client(key, base_url=DEFTROUTER_BASE_URL)
    if client is None:
        raise _NoLineRetry("Deftrouter client unavailable. Check the 'openai' package.")
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    try:
        return _openai_chat(client, messages, model, want_json=want_json,
                            max_backoff_retries=1, usage_provider="deftrouter")
    except Exception as exc:
        # The SDK error may include the response body. Keep it out of the job log.
        status = getattr(exc, "status_code", None)
        detail = f" (HTTP {status})" if isinstance(status, int) else ""
        raise _NoLineRetry(f"Deftrouter translation failed{detail}") from None


# Provider registry — register a new LLM by adding its chat adapter here.
LLM_PROVIDERS: Dict[str, Dict] = {
    "openai": {"chat": _openai_chat_text, "default_model": DEFAULT_OPENAI_MODEL,
               "env_key": "OPENAI_API_KEY"},
    "anthropic": {"chat": _anthropic_chat_text, "default_model": DEFAULT_ANTHROPIC_MODEL,
                  "env_key": "ANTHROPIC_API_KEY"},
    "openrouter": {"chat": _openrouter_chat_text, "default_model": DEFAULT_OPENROUTER_MODEL,
                   "env_key": "OPENROUTER_API_KEY", "base_url": OPENROUTER_BASE_URL},
    "deftrouter": {"chat": _deftrouter_chat_text, "default_model": DEFAULT_DEFTROUTER_MODEL,
                   "env_key": "DEFTROUTER_API_KEY", "base_url": DEFTROUTER_BASE_URL},
}


_TRANSLATION_PREFIX_RE = re.compile(
    r'^\s*(translation|translated|перевод|traduction|翻译|çeviri|tərcümə)\s*[:：\-]\s*',
    re.IGNORECASE)


def _clean_line(text: str) -> str:
    """Strip surrounding quotes and common leaked prefixes like 'Translation:' from a line."""
    t = (text or "").strip()
    t = _TRANSLATION_PREFIX_RE.sub("", t)
    return t.strip().strip('"').strip("'").strip()


# Translation prompt = a fixed "machinery" layer (output format, exact line count, and
# timing/isochrony rules) that stays LOCKED, plus an optional operator "style" layer (tone,
# register, domain, brand voice). The style guidance is layered ON TOP of the built-in prompt:
# with no guidance the prompt is byte-identical to the original, so the default translation
# behaviour never changes, and a custom style can never strip the format/timing requirements.
# ── Glossary: names and terms the translation keeps (audit F-05) ──
# Each glossary term in a line is swapped for a numbered mark before the line is translated
# and put back after, so no translator can translate, respell or drop it unnoticed. A line
# whose translation lost a mark is translated again; the mark carries a suffix the target
# language puts on names (Turkish "POC'ye", Azerbaijani "Voxa-nın").
_MARK = "⟦{}⟧"
_MARK_RE = re.compile(r"⟦(\d+)⟧")
# How a suffix is joined to a name: Turkish writes an apostrophe, Azerbaijani a hyphen.
_SUFFIX_JOIN = {"tr": "'", "az": "-"}
MARKS_RULE = ("Some words are written as marks like ⟦1⟧: each stands for a name or term that "
              "must stay as it is. Copy every mark exactly once, unchanged, where its word "
              "belongs in the translation, and write any case ending or suffix right after it "
              "(⟦1⟧'ye).")


class GlossaryTerm(NamedTuple):
    source: str     # as it may appear in the video's lines (matched ignoring case)
    target: str     # as the dub writes it


def parse_glossary(text: str) -> List[GlossaryTerm]:
    """Glossary lines: `term` (kept as written) or `source => target`; a line starting with #
    is a comment. A term given twice keeps its first entry. Pure."""
    terms: List[GlossaryTerm] = []
    seen = set()
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        source, _, target = (part.strip() for part in line.partition("=>"))
        target = target or source
        if not source or source.casefold() in seen:
            continue
        seen.add(source.casefold())
        terms.append(GlossaryTerm(source, target))
    return terms


def _glossary_pattern(terms: Sequence[GlossaryTerm]) -> Optional[re.Pattern]:
    if not terms:
        return None
    ordered = sorted(terms, key=lambda t: len(t.source), reverse=True)   # "Hugging Face" first
    return re.compile(r"(?<!\w)(" + "|".join(re.escape(t.source) for t in ordered) + r")(?!\w)",
                      re.IGNORECASE)


def protect_terms(text: str, terms: Sequence[GlossaryTerm]) -> Tuple[str, List[str]]:
    """`text` with each glossary term in it replaced by a mark, ⟦1⟧, ⟦2⟧ ... (one per
    occurrence), and what each mark stands for in the dub. Pure."""
    pattern = _glossary_pattern(terms)
    if pattern is None:
        return text, []
    by_source = {t.source.casefold(): t.target for t in terms}
    targets: List[str] = []

    def mark(match: re.Match) -> str:
        targets.append(by_source[match.group(1).casefold()])
        return _MARK.format(len(targets))
    return pattern.sub(mark, text), targets


def restore_terms(text: str, targets: Sequence[str], lang: str) -> Tuple[str, List[int]]:
    """The translation with its marks turned back into the terms, and the marks it lost (by
    number). A suffix written right after a mark is joined as the target language joins it
    to a name: with an apostrophe in Turkish, a hyphen in Azerbaijani, as written elsewhere.
    Pure."""
    join = _SUFFIX_JOIN.get((lang or "").split("-")[0].lower())
    found = set()

    def term(match: re.Match) -> str:
        k = int(match.group(1))
        if not 1 <= k <= len(targets):
            return ""
        found.add(k)
        sep, suffix = match.group(2), match.group(3)
        if suffix and join is not None:
            return targets[k - 1] + join + suffix
        return targets[k - 1] + (sep or "") + (suffix or "")
    restored = re.sub(r"⟦(\d+)⟧(['’\-]?)(\w*)", term, text)
    return restored, [k for k in range(1, len(targets) + 1) if k not in found]


def load_glossary(path: str) -> List[GlossaryTerm]:
    return parse_glossary(Path(path).read_text(encoding="utf-8-sig"))


def _protect_segments(segments: List[Dict], terms: Sequence[GlossaryTerm]
                      ) -> Tuple[List[Dict], Dict[Tuple, Tuple[str, List[str]]]]:
    """The segments to translate, their glossary terms marked, and for each line that has
    any, keyed by its (start, end), the marked text and what its marks stand for. Pure."""
    if not terms:
        return segments, {}
    out, marks = [], {}
    for seg in segments:
        masked, targets = protect_terms(seg["text"], terms)
        if targets:
            marks[(seg["start"], seg["end"])] = (masked, targets)
            seg = {**seg, "text": masked}
        out.append(seg)
    return out, marks


def _translate_one(text: str, args, source_lang: Optional[str]) -> str:
    """One line by the run's translator, as its own request."""
    if args.translator in LLM_PROVIDERS:
        return translate_llm(text, args.target_lang, args.translator,
                             getattr(args, f"{args.translator}_model", None),
                             getattr(args, f"{args.translator}_api_key", None),
                             getattr(args, "translation_prompt", None) or "")
    if args.translator == "google":
        return translate_google_lines([text], args.target_lang, source_lang,
                                      args.ollama_model)[0]
    return translate_with_retry(text, args.target_lang, args.translator, args.ollama_model,
                                source_lang=source_lang)


def _restore_segments(translated: List[Dict], marks: Dict[Tuple, Tuple[str, List[str]]],
                      args, source_lang: Optional[str], logger) -> None:
    """Put the glossary terms back into the translated lines. A line whose translation lost
    a mark is translated again on its own, once; if a mark is still missing, the better of
    the two is kept and the run says which terms the dub may not say."""
    lost: List[str] = []
    for seg in translated:
        if (seg["start"], seg["end"]) not in marks:
            continue
        masked, targets = marks[(seg["start"], seg["end"])]
        text, missing = restore_terms(seg["text"], targets, args.target_lang)
        if missing:
            try:
                again, still = restore_terms(_translate_one(masked, args, source_lang),
                                             targets, args.target_lang)
            except Exception as e:
                logger.warning(f"⚠️  Couldn't translate a line again for its glossary terms "
                               f"({e})")
                again, still = text, missing
            if len(still) < len(missing):
                text, missing = again, still
        seg["text"] = _MARK_RE.sub("", text).strip()
        lost += [targets[k - 1] for k in missing]
    if lost:
        logger.warning(f"⚠️  The translation left out {len(lost)} glossary term(s), even "
                       f"translated again: {', '.join(sorted(set(lost)))}")


def _translation_style_clause(style: str = "") -> str:
    g = (style or "").strip()
    if not g:
        return ""
    return ("Additional style direction from the operator — follow it for tone, register and "
            "word choice, but never at the expense of meaning, timing, or the required output "
            f"format: {g.rstrip('.')}.")


def _with_clause(clause: str) -> str:
    return f" {clause}" if clause else ""


def _build_single_system_prompt(full_lang: str, style: str = "") -> str:
    return (
        f"You are a professional subtitle translator and native-level localization expert "
        f"for {full_lang}. Translate the user's line into {full_lang} so it sounds completely "
        f"natural, fluent and idiomatic — as if originally written and spoken by a native "
        f"speaker. Preserve the exact meaning, tone, emotion and register (formal/informal) "
        f"of the source. Avoid literal, word-for-word or machine-like phrasing. Keep the length "
        f"natural for spoken dubbing (similar speaking duration to the source)."
        f"{_with_clause(_translation_style_clause(style))} "
        f"Do NOT add quotes, notes, explanations, transliteration or any extra text — "
        f"output ONLY the translated line."
    )


def _build_batch_system_prompt(full_lang: str, count: int, budget_note: str = "",
                               style: str = "") -> str:
    return (
        f"You are a professional subtitle translator and native-level localization expert "
        f"for {full_lang}. You receive a contiguous block of subtitle lines from a single video "
        f"and translate ALL of them into {full_lang}. Use the surrounding lines (and any provided "
        f"'context' lines) to keep pronouns, gender, names, terminology, tone and style perfectly "
        f"consistent and natural across the whole block. Each translation must sound like a native "
        f"speaker wrote it and fit roughly the same speaking duration as the source (for dubbing)."
        f"{budget_note}{_with_clause(_translation_style_clause(style))} "
        f"Never merge, split, reorder, add or drop lines, and never translate the 'context' lines. "
        f"Respond ONLY with a JSON object of the form {{\"translations\": [\"...\", \"...\"]}} "
        f"containing EXACTLY {count} items, in the same order as the input 'lines'."
    )


def _llm_translate_single(text: str, target_lang: str, model: str, chat_fn,
                          api_key: Optional[str] = None, style: str = "") -> str:
    """Translate one subtitle line via any provider chat adapter. Returns the source
    text on failure so the caller's retry/fallback chain can take over."""
    full_lang = LANG_MAP.get(target_lang.lower(), target_lang)
    system_prompt = _build_single_system_prompt(full_lang, style)
    if "⟦" in text:
        system_prompt += " " + MARKS_RULE
    try:
        result = chat_fn(system_prompt, text, model, False, api_key)
    except Exception as e:
        _LOG.warning(f"LLM translate error: {e}")
        return text
    result = _clean_line(result)
    return result if result else text


# ─────────────────────────────────────────────
#  Context-aware batch translation (Task C)
# ─────────────────────────────────────────────
DEFAULT_LLM_BATCH_SIZE = 25   # subtitle lines translated together per API call
_LLM_CONTEXT_OVERLAP = 3      # previous lines passed as context across chunk boundaries


def _parse_batch_translations(raw: str, expected: int) -> Optional[List[str]]:
    """Parse the model's JSON response into exactly `expected` translation strings.
    Returns None if the response can't be parsed or the count doesn't match."""
    if not raw:
        return None
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\s*", "", s).rstrip("`").strip()
    try:
        data = json.loads(s)
    except Exception:
        return None
    arr = None
    if isinstance(data, list):
        arr = data
    elif isinstance(data, dict):
        arr = data.get("translations")
        if arr is None:
            arr = data.get("lines")
    if not isinstance(arr, list) or len(arr) != expected:
        return None
    return [_clean_line(str(x)) for x in arr]


def _llm_translate_chunk(chunk: List[str], full_lang: str, target_lang: str, model: str,
                         chat_fn, api_key: Optional[str],
                         context_pairs: List[Tuple[str, str]],
                         chunk_max_chars: Optional[List[int]] = None,
                         style: str = "") -> List[str]:
    """Translate one contiguous chunk of subtitle lines in a single API call, with mutual
    context. When chunk_max_chars is given, each translation is length-budgeted so it stays
    speakable within the source segment's time (isochrony). Falls back to per-line."""
    budget_note = ""
    if chunk_max_chars:
        budget_note = (
            " Each input line is an object with 'text' and a 'max_chars' budget: keep that "
            "line's translation at most about 'max_chars' characters so it is naturally "
            "speakable within the original segment's duration (this is a dub — matched timing "
            "matters). If a literal translation would exceed the budget, condense it with "
            "shorter, more natural phrasing — but NEVER drop information or meaning. Still "
            "produce exactly one translation per input line, in order."
        )
    if any("⟦" in t for t in chunk):
        budget_note += " " + MARKS_RULE
    system_prompt = _build_batch_system_prompt(full_lang, len(chunk), budget_note, style)
    if chunk_max_chars:
        lines = [{"text": t, "max_chars": c} for t, c in zip(chunk, chunk_max_chars)]
    else:
        lines = chunk
    user_obj: Dict = {"lines": lines}
    if context_pairs:
        user_obj["context"] = [{"source": s, "translation": t} for s, t in context_pairs]
    user = json.dumps(user_obj, ensure_ascii=False)

    try:
        raw = chat_fn(system_prompt, user, model, True, api_key)
    except _NoLineRetry as e:
        _LOG.warning(f"LLM batch error: {e} — keeping the source lines")
        return list(chunk)
    except Exception as e:
        _LOG.warning(f"LLM batch error: {e} — falling back to per-line for this chunk")
        return [_llm_translate_single(t, target_lang, model, chat_fn, api_key, style)
                for t in chunk]

    parsed = _parse_batch_translations(raw, len(chunk))
    if parsed is not None:
        return parsed
    _LOG.warning("LLM batch: response count/parse mismatch — "
                 "falling back to per-line for this chunk")
    return [_llm_translate_single(t, target_lang, model, chat_fn, api_key) for t in chunk]


def _llm_translate_batch(texts: List[str], target_lang: str, model: str, chat_fn,
                         api_key: Optional[str] = None,
                         batch_size: int = DEFAULT_LLM_BATCH_SIZE,
                         max_chars: Optional[List[int]] = None,
                         style: str = "") -> List[str]:
    """Translate a full list of subtitle lines using context-aware chunked LLM calls.
    Output length and order always match the input; falls back to the source on failure.
    `max_chars` (parallel to texts) length-budgets each line for dub isochrony."""
    full_lang = LANG_MAP.get(target_lang.lower(), target_lang)
    if batch_size < 1:
        batch_size = DEFAULT_LLM_BATCH_SIZE

    results: List[str] = []
    for start in tqdm(range(0, len(texts), batch_size),
                      desc="LLM batch translate", unit="chunk"):
        chunk = texts[start:start + batch_size]
        chunk_max_chars = max_chars[start:start + batch_size] if max_chars else None

        # Carry a short tail of the previous chunk as cross-boundary context.
        context_pairs: List[Tuple[str, str]] = []
        if start > 0 and _LLM_CONTEXT_OVERLAP > 0:
            ctx_src = texts[max(0, start - _LLM_CONTEXT_OVERLAP):start]
            ctx_tr = results[max(0, start - _LLM_CONTEXT_OVERLAP):start]
            context_pairs = list(zip(ctx_src, ctx_tr))

        translated = _llm_translate_chunk(chunk, full_lang, target_lang, model,
                                          chat_fn, api_key, context_pairs, chunk_max_chars,
                                          style)
        if len(translated) != len(chunk):   # final alignment safety net
            translated = [_llm_translate_single(t, target_lang, model, chat_fn, api_key, style)
                          for t in chunk]
        results.extend(translated)

    return results


DEFAULT_SPEECH_RATE_CPS = 15.0   # rough natural speaking rate (chars/sec) for length budgets
RATE_RUNS_KEPT = 10              # the dubs a speaking rate is learnt from (audit F-06)


# ── VOXA_HOME: everything Voxa keeps, in one folder (audit F-10) ──
# Unset, Voxa keeps what it always has where it always has: ~/.voxa (engines, the update check,
# the speaking rates), the console's .voxa_serve and .env in the folder it starts in, the
# models' caches where their libraries put them. Set, all of it goes under that folder (a pod's
# network volume, say): serve/, .env, engines/, cache/.


def voxa_home() -> Path:
    """VOXA_HOME, else ~/.voxa: where the engines, the update check and the speaking rates
    are kept."""
    home = os.environ.get("VOXA_HOME", "").strip()
    return Path(home).expanduser() if home else Path.home() / ".voxa"


def default_env_file() -> str:
    """The .env a run reads keys from: VOXA_HOME's, if set, else the one in this folder."""
    home = os.environ.get("VOXA_HOME", "").strip()
    return str(Path(home).expanduser() / ".env") if home else ".env"


def apply_voxa_home() -> None:
    """Under VOXA_HOME, the models' caches go to its cache/ folder too (Hugging Face, Whisper
    and torch's), unless they were set already. Without it, nothing changes."""
    home = os.environ.get("VOXA_HOME", "").strip()
    if not home:
        return
    cache = Path(home).expanduser() / "cache"
    for name, path in (("XDG_CACHE_HOME", cache), ("HF_HOME", cache / "huggingface"),
                       ("TORCH_HOME", cache / "torch")):
        os.environ.setdefault(name, str(path))


def speech_rates_file() -> Path:
    return voxa_home() / "speech_rates.json"


def _rate_key(engine: str, lang: str) -> str:
    return f"{engine}:{(lang or '').split('-')[0].lower()}"


def learnt_speech_rate(engine: str, lang: str, path: Optional[Path] = None) -> Optional[float]:
    """How fast `engine` has spoken `lang`, in characters a second: the median of its last
    RATE_RUNS_KEPT dubs (each the median of its lines), or None before its first. Engines
    differ: on an A100, VoxCPM2 spoke Turkish at 16.4 to 17.2 characters a second and
    Chatterbox at 14.4, against the 15 every line was budgeted by."""
    try:
        data = json.loads((path or speech_rates_file()).read_text(encoding="utf-8"))
        runs = [float(r) for r in data.get(_rate_key(engine, lang), []) if float(r) > 0]
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    return round(statistics.median(runs), 2) if runs else None


def record_speech_rate(engine: str, lang: str, rate: float,
                       path: Optional[Path] = None) -> None:
    """Keep this dub's speaking rate for the next dubs' length budgets. Never raises."""
    path = path or speech_rates_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}                       # none yet, or unreadable: start again
    if not isinstance(data, dict):
        data = {}
    try:
        key = _rate_key(engine, lang)
        data[key] = ([r for r in data.get(key, []) if isinstance(r, (int, float))]
                     + [round(float(rate), 2)])[-RATE_RUNS_KEPT:]
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        tmp.replace(path)
    except (OSError, ValueError, TypeError):
        pass


def shorten_before_voicing(segments: List[Dict], args, logger) -> int:
    """Say in fewer words, before they are voiced, the translated lines too long for their
    time at the run's speaking rate (lines_to_shorten), with its LLM translator; how many
    were. Without one, or for subtitles only, nothing changes, and placement still shortens
    a line that turns out too long once voiced."""
    shorten = _line_shortener(args)
    if shorten is None or getattr(args, "subtitles_only", False):
        return 0
    rate = getattr(args, "speech_rate_used", None) or args.speech_rate
    todo = lines_to_shorten(segments, rate)
    if not todo:
        return 0

    def one(item):
        k, max_chars = item
        try:
            return k, shorten(segments[k]["text"], max_chars)
        except Exception as e:
            logger.warning(f"⚠️  line {k + 1}: couldn't get a shorter wording ({e})")
            return k, None
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as pool:
        answers = list(pool.map(one, todo))
    done = 0
    for k, shorter in answers:
        if shorter and len(shorter) < len(segments[k]["text"]):
            segments[k]["text"] = shorter
            done += 1
    logger.info(f"📝 {done} of {len(todo)} line(s) too long for their time at {rate:g} "
                f"characters a second said in fewer words before voicing")
    return done


def lines_to_shorten(segments: List[Dict], rate: float) -> List[Tuple[int, int]]:
    """The translated lines that would run past their time when spoken at `rate` characters a
    second, by the measure the placement pass uses (_worth_shortening), with the characters
    each may have: (index, max_chars). Saying them shorter before they are voiced saves voicing
    them twice. Pure."""
    out = []
    for k, seg in enumerate(segments):
        text = (seg.get("text") or "").strip()
        if not text or rate <= 0:
            continue
        start_ms, end_ms = seg["start"] * 1000.0, seg["end"] * 1000.0
        nxt = segments[k + 1]["start"] * 1000.0 if k + 1 < len(segments) else None
        room = _dub_target_ms(end_ms - start_ms, start_ms, nxt)
        spoken = len(text) * 1000.0 / rate
        needed = spoken / room if room > 0 else math.inf
        if needed > SHORTEN_ABOVE and (not math.isfinite(needed)
                                       or spoken / NATURAL_SPEEDUP - room
                                       > SHORTEN_MIN_EXCESS_MS):
            max_chars = int(room * NATURAL_SPEEDUP * rate / 1000.0 * 0.95)
            if 0 < max_chars < len(text):
                out.append((k, max_chars))
    return out


def _duration_to_max_chars(seconds: float, cps: float = DEFAULT_SPEECH_RATE_CPS) -> int:
    """Character budget for a translation to stay speakable within `seconds` at ~cps
    chars/second. Floored so very short segments still get a usable budget."""
    return max(12, int(seconds * cps))


def _line_budgets(segments: List[Dict], cps: float = DEFAULT_SPEECH_RATE_CPS) -> List[int]:
    """The character budget for each line's translation: what can be said at `cps` in the time
    placement gives the line (_plan_line), from its start to MIN_INTER_LINE_GAP_MS before the
    next line, or its own spoken time if that is longer. Budgeting only the spoken time, as
    before, squeezed a line followed by a pause into fewer words than it had room for. Pure."""
    budgets = []
    for k, seg in enumerate(segments):
        room = max(0.0, seg["end"] - seg["start"])
        if k + 1 < len(segments):
            room = max(room, segments[k + 1]["start"] - seg["start"]
                       - MIN_INTER_LINE_GAP_MS / 1000.0)
        budgets.append(_duration_to_max_chars(room, cps))
    return budgets


def _shorten_for_time(text: str, max_chars: int, target_lang: str, provider: str,
                      model: Optional[str] = None, api_key: Optional[str] = None,
                      style: str = "") -> Optional[str]:
    """`text`, a line of the dub that is too long to say in its time, reworded by the LLM
    translator in at most about max_chars characters with its meaning kept. None when the
    answer isn't a shorter line in the same language."""
    full_lang = LANG_MAP.get(target_lang.lower(), target_lang)
    system = (
        f"You edit {full_lang} dubbing scripts. The line you get is too long to say in the time "
        f"the speaker on screen takes. Rewrite it in {full_lang} so it is quicker to say, in "
        f"at most {max_chars} characters if that can be done without changing what it means. "
        f"Keep its meaning exactly, with every name, number and fact in it, and who is "
        f"speaking to whom; use shorter words and phrasing, and leave out only filler. If it "
        f"can't be that short and mean the same, make it as short as it can be and still mean "
        f"the same."
        f"{_with_clause(_translation_style_clause(style))} "
        f"{MARKS_RULE + ' ' if '⟦' in text else ''}"
        f"Output only the rewritten line."
    )
    if provider == "ollama":
        out = _clean_line(_ollama_chat(system, text, model or "llama3"))
    else:
        p = LLM_PROVIDERS[provider]
        out = _clean_line(p["chat"](system, text, model or p["default_model"], False, api_key))
    if not out or len(out) >= len(text) or _foreign_scripts(out, target_lang):
        return None
    return out


def _line_shortener(args) -> Optional[Callable[[str, int], Optional[str]]]:
    """How this run says a line in fewer words when it is too long for its time: with its LLM
    translator, if it has one (_TimingRun.shorten). With a glossary, its terms are held out
    of the rewording as they are out of the translation, and a rewording that drops one is
    not used."""
    shorten = _plain_shortener(args)
    terms = getattr(args, "glossary_terms", None)
    if shorten is None or not terms:
        return shorten
    by_target = [GlossaryTerm(t.target, t.target) for t in terms]

    def keeping_terms(text: str, max_chars: int) -> Optional[str]:
        masked, targets = protect_terms(text, by_target)
        if not targets:
            return shorten(text, max_chars)
        shorter = shorten(masked, max_chars)
        if not shorter:
            return None
        restored, missing = restore_terms(shorter, targets, args.target_lang)
        return None if missing or len(restored) >= len(text) else restored
    return keeping_terms


def _plain_shortener(args) -> Optional[Callable[[str, int], Optional[str]]]:
    provider = getattr(args, "translator", None)
    style = getattr(args, "translation_prompt", None) or ""
    if provider == "ollama":
        model = getattr(args, "ollama_model", None)
        return lambda text, max_chars: _shorten_for_time(text, max_chars, args.target_lang,
                                                         "ollama", model, None, style)
    if provider not in LLM_PROVIDERS:
        return None
    model = getattr(args, f"{provider}_model", None)
    key = getattr(args, f"{provider}_api_key", None)
    style = getattr(args, "translation_prompt", None) or ""
    return lambda text, max_chars: _shorten_for_time(text, max_chars, args.target_lang,
                                                     provider, model, key, style)


def translate_llm(text: str, target_lang: str, provider: str, model: Optional[str] = None,
                  api_key: Optional[str] = None, style: str = "") -> str:
    """Single-line translation via the named LLM provider from LLM_PROVIDERS."""
    p = LLM_PROVIDERS[provider]
    return _llm_translate_single(text, target_lang, model or p["default_model"],
                                 p["chat"], api_key, style)


def translate_llm_batch(texts: List[str], target_lang: str, provider: str,
                        model: Optional[str] = None, api_key: Optional[str] = None,
                        batch_size: int = DEFAULT_LLM_BATCH_SIZE,
                        max_chars: Optional[List[int]] = None, style: str = "") -> List[str]:
    """Context-aware batch translation via the named LLM provider from LLM_PROVIDERS.
    `max_chars` length-budgets each line for dub timing (SY3); `style` adds optional operator
    tone/register guidance on top of the locked prompt."""
    p = LLM_PROVIDERS[provider]
    return _llm_translate_batch(texts, target_lang, model or p["default_model"],
                                p["chat"], api_key, batch_size, max_chars, style)


# Letters of the scripts a translation can slip into by mistake, as Unicode ranges. Latin isn't
# here: brand names, acronyms and code stay in Latin letters in any language.
_SCRIPT_RANGES = {
    "Cyrillic": ((0x0400, 0x052F),),
    "Greek": ((0x0370, 0x03FF),),
    "Armenian": ((0x0530, 0x058F),),
    "Hebrew": ((0x0590, 0x05FF),),
    "Arabic": ((0x0600, 0x06FF), (0x0750, 0x077F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF)),
    "Devanagari": ((0x0900, 0x097F),),
    "Bengali": ((0x0980, 0x09FF),),
    "Thai": ((0x0E00, 0x0E7F),),
    "Georgian": ((0x10A0, 0x10FF),),
    "Hangul": ((0x1100, 0x11FF), (0x3130, 0x318F), (0xAC00, 0xD7AF)),
    "Kana": ((0x3040, 0x30FF),),
    "Han": ((0x3400, 0x4DBF), (0x4E00, 0x9FFF)),
}
# The scripts of those a language is written in. A language not listed is written in Latin.
_LANGUAGE_SCRIPTS = {
    **{code: {"Cyrillic"} for code in ("ru", "uk", "be", "bg", "sr", "mk", "kk", "ky", "tg",
                                       "mn", "tt", "ba")},
    "el": {"Greek"}, "hy": {"Armenian"}, "he": {"Hebrew"}, "yi": {"Hebrew"},
    **{code: {"Arabic"} for code in ("ar", "fa", "ur", "ps", "ug", "sd")},
    **{code: {"Devanagari"} for code in ("hi", "mr", "ne", "sa")},
    "bn": {"Bengali"}, "th": {"Thai"}, "ka": {"Georgian"},
    "ko": {"Hangul", "Han"}, "ja": {"Kana", "Han"}, "zh": {"Han"},
}


def _foreign_scripts(text: str, target_lang: str) -> List[str]:
    """The scripts in `text` that `target_lang` isn't written in — Chinese characters an LLM
    slipped into a Turkish line, say. A TTS can't read those as the target language. Pure."""
    allowed = _LANGUAGE_SCRIPTS.get((target_lang or "")[:2].lower(), set())
    found = []
    for ch in text or "":
        cp = ord(ch)
        if cp < 0x0370:                              # ASCII and Latin, which never count
            continue
        for script, ranges in _SCRIPT_RANGES.items():
            if script not in allowed and script not in found and \
                    any(lo <= cp <= hi for lo, hi in ranges):
                found.append(script)
    return found


def _strip_foreign_scripts(text: str, target_lang: str) -> str:
    """`text` without letters of the scripts _foreign_scripts finds, spacing tidied. Pure."""
    foreign = set(_foreign_scripts(text, target_lang))
    kept = "".join(ch for ch in text if not any(
        lo <= ord(ch) <= hi for script in foreign for lo, hi in _SCRIPT_RANGES[script]))
    return re.sub(r"\s{2,}", " ", kept).strip()


def _is_untranslated(source: str, output: Optional[str]) -> bool:
    """A translator that fails — a rate limit, an unreachable Ollama, a bad key — hands the source
    text back, so an empty or unchanged line counts as untranslated. Pure."""
    out = (output or "").strip()
    return not out or out == (source or "").strip()


def _translation_failed(untranslated: int, checked: int) -> bool:
    """True when the translator failed outright, rather than leaving a few lines that legitimately
    stay the same (names, numbers): at least half of them untranslated. Pure."""
    return checked > 0 and untranslated >= max(1, (checked + 1) // 2)


def _translation_unusable(untranslated: int, checked: int) -> bool:
    """True when a run must stop rather than dub: nothing was translated, or at least two lines
    and half of them weren't. Stricter than _translation_failed on short clips — there the cost
    of a false alarm is a blocked run, not a harmless retry — so a lone "OK." that a translator
    rightly leaves alone never stops one. Whenever this fires, the fallback would have too. Pure."""
    if checked == 0:
        return False
    return untranslated == checked or (untranslated >= 2 and untranslated * 2 >= checked)


def _untranslated_lines(merged_segments: List[Dict],
                        translated_segments: List[Dict]) -> Tuple[List[str], int]:
    """(source lines that came back untranslated, lines checked). Each output is matched to its
    source by timestamps, which translation copies unchanged. Pure."""
    source = {(seg["start"], seg["end"]): seg["text"].strip()
              for seg in merged_segments if (seg.get("text") or "").strip()}
    untranslated, checked = [], 0
    for seg in translated_segments:
        src = source.get((seg["start"], seg["end"]))
        if src is None:
            continue
        checked += 1
        if _is_untranslated(src, seg.get("text")):
            untranslated.append(src)
    return untranslated, checked


def _apply_translation_fallback(texts: List[str], translated: List[str], args, logger) -> List[str]:
    """If the primary translator left most lines untranslated (an outage or an invalid key
    makes an LLM translator echo the source; Google gives it back when it turns a network
    away), re-translate those lines with the configured --fallback-translator. Only triggers
    on a substantial failure (≥ half the lines), so a few legitimately-identical lines
    (proper nouns, numbers) don't set it off; re-translating those would be harmless anyway.
    Returns the (possibly repaired) list, same length and order."""
    fb = getattr(args, "fallback_translator", None)
    if not fb or not texts:
        return translated
    failed = [i for i, (s, t) in enumerate(zip(texts, translated)) if _is_untranslated(s, t)]
    if not _translation_failed(len(failed), len(texts)):
        return translated
    logger.warning(f"⚠️  {args.translator} left {len(failed)}/{len(texts)} lines untranslated "
                   f"— falling back to {fb} for those lines")
    fb_texts = [texts[i] for i in failed]
    try:
        if fb in LLM_PROVIDERS:
            fb_out = translate_llm_batch(
                fb_texts, args.target_lang, fb,
                model=getattr(args, f"{fb}_model", None),
                api_key=getattr(args, f"{fb}_api_key", None),
                batch_size=args.llm_batch_size)
        else:
            fb_out = [translate_with_retry(t, args.target_lang, fb, args.ollama_model)
                      for t in fb_texts]
    except Exception as e:
        logger.error(f"Fallback translator {fb} also failed: {e}")
        return translated
    repaired = list(translated)
    for idx, val in zip(failed, fb_out):
        if (val or "").strip():
            repaired[idx] = val
    return repaired


def _translate_line(text: str, translator: str, args) -> str:
    """One line through one translator, the way the run translates (for a retry)."""
    if translator in LLM_PROVIDERS:
        return translate_llm_batch(
            [text], args.target_lang, translator,
            model=getattr(args, f"{translator}_model", None),
            api_key=getattr(args, f"{translator}_api_key", None),
            batch_size=1, style=getattr(args, "translation_prompt", None) or "")[0]
    return translate_with_retry(text, args.target_lang, translator, args.ollama_model)


def _repair_foreign_scripts(merged_segments: List[Dict], translated_segments: List[Dict],
                            args, logger) -> int:
    """Fix translated lines that contain letters of a script the target language isn't
    written in (an LLM slipping Chinese into Turkish): translate the line again, then with
    --fallback-translator, and if it's still mixed, drop the foreign letters so the voice
    doesn't stumble over them. Changes translated_segments in place; returns how many lines
    needed it."""
    source = {(seg["start"], seg["end"]): seg["text"].strip() for seg in merged_segments}
    retries = [args.translator] + [fb for fb in [getattr(args, "fallback_translator", None)]
                                   if fb and fb != args.translator]
    repaired = 0
    for seg in translated_segments:
        scripts = _foreign_scripts(seg.get("text", ""), args.target_lang)
        src = source.get((seg["start"], seg["end"]))
        if not scripts or not src:
            continue
        repaired += 1
        logger.warning(f"⚠️  A translated line has {'/'.join(scripts)} letters, which "
                       f"'{args.target_lang}' isn't written in: \"{seg['text'][:60]}\"")
        for translator in retries:
            try:
                again = _translate_line(src, translator, args)
            except Exception as e:
                logger.debug(f"retranslating with {translator} failed: {e}")
                continue
            if (again or "").strip() and not _is_untranslated(src, again) and \
                    not _foreign_scripts(again, args.target_lang):
                seg["text"] = again.strip()
                logger.info(f"   ✓ translated again with {translator}: \"{seg['text'][:60]}\"")
                break
        else:
            seg["text"] = _strip_foreign_scripts(seg["text"], args.target_lang)
            logger.warning(f"   still mixed after a retry; the {'/'.join(scripts)} letters "
                           f"were dropped: \"{seg['text'][:60]}\"")
    return repaired


class DiarizationError(RuntimeError):
    """Speaker diarization could not run (pyannote missing, no HF token, or a model error)."""


_PYANNOTE_HINT = (
    "Speaker diarization needs pyannote.audio and a Hugging Face token — "
    "install with:  pip install 'voxa-dub[diarize]'  then set HF_TOKEN "
    "(accept the model terms at hf.co/pyannote/speaker-diarization-3.1 first)")


def _pyannote_available() -> bool:
    try:
        import pyannote.audio  # noqa: F401
        return True
    except Exception:
        return False


def _assign_speaker(seg: Dict, turns: Sequence[Tuple[str, float, float]]) -> Optional[str]:
    """Label a segment with the diarization turn (speaker, start, end) it overlaps most in
    time. Pure — the testable core of diarization. Returns None if nothing overlaps."""
    best, best_overlap = None, 0.0
    for spk, s, e in turns:
        overlap = min(seg['end'], e) - max(seg['start'], s)
        if overlap > best_overlap:
            best, best_overlap = spk, overlap
    return best


# Diarization turns shorter than this are almost always spurious — a clipped word or a brief
# overlap misattributed to a new speaker. Dropping them before assignment reduces flicker (P2).
MIN_DIARIZATION_TURN_S = 0.25


def _filter_short_turns(turns: Sequence[Tuple[str, float, float]],
                        min_dur: float = MIN_DIARIZATION_TURN_S) -> List[Tuple[str, float, float]]:
    """Drop diarization turns shorter than min_dur (likely noise). Never returns empty for a
    non-empty input — if every turn is short the audio is simply brief, so keep it as-is."""
    kept = [t for t in turns if (t[2] - t[1]) >= min_dur]
    return kept or list(turns)


def _nearest_turn_speaker(seg: Dict,
                          turns: Sequence[Tuple[str, float, float]]) -> Optional[str]:
    """Speaker of the turn nearest in time to a segment that overlaps none — a better fallback
    than an arbitrary first turn when a segment lands in a diarization gap. Pure."""
    best, best_gap = None, None
    mid = (seg['start'] + seg['end']) / 2.0
    for spk, s, e in turns:
        gap = 0.0 if s <= mid <= e else min(abs(mid - s), abs(mid - e))
        if best_gap is None or gap < best_gap:
            best, best_gap = spk, gap
    return best


# Two pyannote speaker embeddings this close (cosine) are almost certainly the same voice that the
# clustering over-split into two labels. Same-speaker pairs sit ~0.7-0.9, different speakers ~0-0.4,
# so this threshold catches an over-split while staying clear of two genuinely similar voices.
SPEAKER_MERGE_COSINE = 0.5


def _merge_similar_speakers(turns: Sequence[Tuple[str, float, float]], labels: Sequence[str],
                            embeddings, threshold: float = SPEAKER_MERGE_COSINE
                            ) -> List[Tuple[str, float, float]]:
    """Fold speakers whose voice embeddings are near-identical into one (P3): pyannote sometimes
    splits a single clean voice into two labels, which would then be dubbed in two voices. Merges
    by embedding, not time or duration, so it never mislabels the way a positional heuristic would;
    the longer-speaking label in each cluster is the one kept. Pure — `labels[i]` pairs with
    `embeddings[i]`; returns the turns unchanged when nothing merges, embeddings are missing, or the
    shape is unexpected (so pyannote < 4, which exposes no embeddings, is unaffected)."""
    if embeddings is None or len(labels) < 2:
        return list(turns)
    import numpy as np
    emb = np.asarray(embeddings, dtype="float64")
    if emb.ndim != 2 or emb.shape[0] != len(labels):
        return list(turns)
    dur: Dict[str, float] = {}
    for spk, s, e in turns:
        dur[spk] = dur.get(spk, 0.0) + (e - s)
    normed = emb / (np.linalg.norm(emb, axis=1, keepdims=True) + 1e-9)
    parent = {lab: lab for lab in labels}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    n = len(labels)
    for i in range(n):
        for j in range(i + 1, n):
            if float(normed[i] @ normed[j]) >= threshold:
                ri, rj = find(labels[i]), find(labels[j])
                if ri != rj:
                    parent[rj] = ri
    groups: Dict[str, List[str]] = {}
    for lab in labels:
        groups.setdefault(find(lab), []).append(lab)
    remap: Dict[str, str] = {}
    for members in groups.values():
        rep = max(members, key=lambda lab: dur.get(lab, 0.0))
        for lab in members:
            remap[lab] = rep
    if all(remap[lab] == lab for lab in labels):
        return list(turns)
    return [(remap.get(spk, spk), s, e) for spk, s, e in turns]


def diarize_segments(audio_path: str, segments: List[Dict], *, num_speakers: Optional[int] = None,
                     min_speakers: Optional[int] = None, max_speakers: Optional[int] = None,
                     hf_token: Optional[str] = None, device: str = "auto") -> List[Dict]:
    """Tag every transcription segment with a 'speaker' from pyannote diarization; returns a new
    list (inputs untouched). Optional feature: pyannote.audio is an extra and its pretrained
    model is Hugging-Face-gated — MIT-licensed, but you must accept its terms and pass a token
    (no commercial restriction). Raises DiarizationError, with guidance, when it cannot run."""
    token = hf_token or os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN")
    if not token:
        raise DiarizationError(_PYANNOTE_HINT)
    try:
        from pyannote.audio import Pipeline
    except Exception as e:
        raise DiarizationError(_PYANNOTE_HINT) from e
    try:
        try:
            pipeline = Pipeline.from_pretrained("pyannote/speaker-diarization-3.1",
                                                token=token)
        except TypeError:
            # pyannote.audio < 4 spelled the token argument use_auth_token.
            pipeline = Pipeline.from_pretrained("pyannote/speaker-diarization-3.1",
                                                use_auth_token=token)
        device = pick_device(device)
        if device != "cpu":
            pipeline.to(torch.device(device))
        # An exact count wins; otherwise optional bounds curb over-/under-splitting. pyannote
        # does the constrained clustering itself, so this never mislabels the way a hand-rolled
        # merge would.
        if num_speakers:
            opts = {"num_speakers": num_speakers}
        else:
            opts = {}
            if min_speakers:
                opts["min_speakers"] = min_speakers
            if max_speakers:
                opts["max_speakers"] = max_speakers
        try:
            try:
                result = pipeline(audio_path, **opts)
            except Exception as e:
                if device != "mps" or isinstance(e, TypeError):
                    raise
                # Apple's GPU is experimental: diarize on the CPU rather than not at all.
                _LOG.warning(f"⚠️  Diarization failed on Apple's GPU ({str(e)[:160]}); "
                             f"diarizing on the CPU instead")
                pipeline.to(torch.device("cpu"))
                result = pipeline(audio_path, **opts)
        except TypeError:
            # A pyannote build that doesn't accept these bounds shouldn't break diarization —
            # fall back to an unconstrained (or exact-count) run.
            result = pipeline(audio_path,
                              **({"num_speakers": num_speakers} if num_speakers else {}))
        # pyannote.audio >= 4 wraps the result; the Annotation is on .speaker_diarization.
        annotation = getattr(result, "speaker_diarization", result)
        turns = [(str(label), float(turn.start), float(turn.end))
                 for turn, _, label in annotation.itertracks(yield_label=True)]
        # Auto mode (no count/bounds) is where an unconstrained clustering over-splits a single
        # voice into two labels; fold those back together by their speaker embeddings.
        if not (num_speakers or min_speakers or max_speakers):
            labels = list(annotation.labels()) if hasattr(annotation, "labels") \
                else sorted({t[0] for t in turns})
            turns = _merge_similar_speakers(turns, labels,
                                            getattr(result, "speaker_embeddings", None))
    except Exception as e:
        raise DiarizationError(f"pyannote diarization failed: {e}") from e
    turns = _filter_short_turns(turns)
    fallback = turns[0][0] if turns else "SPEAKER_00"
    out: List[Dict] = []
    for seg in segments:
        tagged = dict(seg)
        tagged['speaker'] = (_assign_speaker(seg, turns)
                             or _nearest_turn_speaker(seg, turns) or fallback)
        out.append(tagged)
    return out


def merge_segments_into_sentences(segments: List[Dict], max_duration: float = 10.0) -> List[Dict]:
    """Merge Whisper's short segments into sentence-sized blocks. When segments carry a
    'speaker' (from diarization), a block never spans a speaker change — a merged sentence must
    belong to one speaker, or two people would be voiced as one line. With no 'speaker' present
    the speaker logic is inert, so the output is byte-for-byte identical to the pre-diarization
    behaviour."""
    sentence_endings = re.compile(r'[.!?;:]\s*$')
    merged = []
    cur = {'text': '', 'start': None, 'end': None, 'speaker': None}

    def _flush():
        if cur['text']:
            entry = {'text': cur['text'], 'start': cur['start'], 'end': cur['end']}
            if cur['speaker'] is not None:
                entry['speaker'] = cur['speaker']
            merged.append(entry)

    for i, seg in enumerate(segments):
        text = seg['text'].strip()
        if not text:
            continue
        spk = seg.get('speaker')
        # A sentence cannot span two speakers: close the block before a speaker change.
        if cur['text'] and spk != cur['speaker']:
            _flush()
            cur = {'text': '', 'start': None, 'end': None, 'speaker': None}
        if cur['start'] is None:
            cur['start'] = seg['start']
            cur['speaker'] = spk
        cur['text'] = (cur['text'] + ' ' + text).strip()
        cur['end'] = seg['end']
        duration = cur['end'] - cur['start']
        has_sentence_end = sentence_endings.search(text)
        has_pause = False
        if i + 1 < len(segments):
            has_pause = (segments[i + 1]['start'] - seg['end']) > 0.5
        if has_sentence_end or duration >= max_duration or has_pause:
            _flush()
            cur = {'text': '', 'start': None, 'end': None, 'speaker': None}

    _flush()
    return merged


# ── Fitting each line into the timeline ───────────────────
# A dubbed line starts where the original line started, and it may run on into the pause
# after it, up to MIN_INTER_LINE_GAP_MS before the next line. When it is longer than that:
#   1. it is played up to NATURAL_SPEEDUP faster, which isn't heard as hurried;
#   2. then it may run past the next line's onset by up to MAX_LAG_MS, which starts the next
#      line that much later; a pause pays the lag back, so it never adds up;
#   3. then faster again, up to MAX_SPEEDUP;
#   4. a line that would need more than SHORTEN_ABOVE, by more than SHORTEN_MIN_EXCESS_MS of
#      speech, is shortened by the LLM translator, when there is one, and voiced again
#      (synthesize_timeline). A line a few hundred ms over is only played faster: rewording a
#      short line saves little time and can change what it says, as "Burada mısınız?" ("are
#      you here?") became "Burada mı?" ("is it here?") in a real dub;
#   5. what still doesn't fit runs on and starts the lines after it late until a pause takes
#      the lag up.
# Speech is never cut off to make room, and never played faster than MAX_SPEEDUP: past about
# 1.25x a voice sounds rushed, and at the 2.5x allowed before, words stopped being words.
MIN_INTER_LINE_GAP_MS = 150.0   # silence always kept between two lines
MAX_LAG_MS = 400.0              # how late a line may start to let the one before it finish
NATURAL_SPEEDUP = 1.10
MAX_SPEEDUP = 1.25
SHORTEN_ABOVE = 1.15
SHORTEN_MIN_EXCESS_MS = 300.0


class LinePlan(NamedTuple):
    start_ms: float     # where the clip starts on the dub's timeline
    speed: float        # its tempo (1.0 = as the engine spoke it)
    end_ms: float       # where it ends
    lag_ms: float       # how much later than the original line it starts
    needed: float       # the tempo it would take to end within MAX_LAG_MS of the next onset
    overrun_ms: float   # how far past that it still ends, at the tempo it got


def _worth_shortening(clip_ms: float, plan: "LinePlan") -> bool:
    """Whether a line is long enough past its time to be said again in fewer words (step 4
    above): it needs more than SHORTEN_ABOVE, and at NATURAL_SPEEDUP more than
    SHORTEN_MIN_EXCESS_MS of it would still be left over. Pure."""
    if plan.needed <= SHORTEN_ABOVE:
        return False
    if not math.isfinite(plan.needed):      # no time left at all
        return True
    return clip_ms / NATURAL_SPEEDUP - clip_ms / plan.needed > SHORTEN_MIN_EXCESS_MS


def _plan_line(clip_ms: float, onset_ms: float, prev_end_ms: Optional[float],
               next_onset_ms: Optional[float], media_end_ms: Optional[float] = None,
               max_speedup: float = MAX_SPEEDUP) -> LinePlan:
    """Where one clip goes on the dub's timeline and how fast it is played, by the steps
    above. prev_end_ms is where the line before it ended (None for the first); the last line
    has no next onset and may use the time to the end of the media. Pure: placement, the
    golden harness and the tests all run this one copy."""
    start = float(onset_ms)
    if prev_end_ms is not None:
        start = max(start, float(prev_end_ms) + MIN_INTER_LINE_GAP_MS)
    if next_onset_ms is not None:
        preferred = float(next_onset_ms) - MIN_INTER_LINE_GAP_MS - start
        limit = preferred + MAX_LAG_MS
    elif media_end_ms is not None:
        preferred = limit = float(media_end_ms) - start
    else:
        preferred = limit = math.inf
    clip = float(clip_ms)
    needed = clip / limit if limit > 0 else math.inf
    speed = 1.0
    if clip > preferred:
        speed = min(clip / preferred, NATURAL_SPEEDUP) if preferred > 0 else NATURAL_SPEEDUP
        if clip / speed > limit:
            speed = needed
        speed = max(1.0, min(speed, max_speedup))
    end = start + clip / speed
    return LinePlan(start, speed, end, start - float(onset_ms), needed,
                    max(0.0, end - (start + limit)))


def _dub_target_ms(own_ms: float, start_ms: float, next_start_ms) -> float:
    """Duration to fit a dubbed line into, anchored at start_ms (Pillar 1). With a known next
    onset the line may extend into the following pause — up to MIN_INTER_LINE_GAP_MS before that
    onset — so a longer translation keeps a natural pace instead of being compressed to its own
    spoken window. It never reaches next_start (that would delay the next line and break the
    anchor), and it never shortens below the line's own window. With no next onset (the last
    line) it keeps its own spoken duration."""
    own = float(own_ms)
    if next_start_ms is None:
        return own
    slot = float(next_start_ms) - float(start_ms)
    return max(own, slot - MIN_INTER_LINE_GAP_MS)


def _sub_start_ms(sub) -> int:
    t = sub.start
    return (t.hours * 3600 + t.minutes * 60 + t.seconds) * 1000 + t.milliseconds


def _sub_end_ms(sub) -> int:
    t = sub.end
    return (t.hours * 3600 + t.minutes * 60 + t.seconds) * 1000 + t.milliseconds


CLIP_LEAD_MS = 40.0    # silence kept before a clip's first sound
CLIP_TAIL_MS = 120.0   # and after its last, so a word's release isn't clipped


def _frame_db(data, sr: int, frame_ms: float = 10.0):
    """A clip's level in dBFS per frame_ms frame, mixed down to mono. Pure."""
    mono = data if data.ndim == 1 else data.mean(axis=1)
    n = max(1, int(sr * frame_ms / 1000.0))
    usable = len(mono) // n * n
    if not usable:
        return np.zeros(0), n
    frames = mono[:usable].reshape(-1, n).astype(np.float64)
    return 10.0 * np.log10(np.mean(frames ** 2, axis=1) + 1e-12), n


def _sound_span(data, sr: int, floor_db: float = -55.0,
                below_peak_db: float = 40.0) -> Optional[Tuple[int, int]]:
    """The first and last sample of a clip's sound: the 10 ms frames louder than both
    floor_db and below_peak_db under its loudest frame. None when no frame is. Pure."""
    db, n = _frame_db(data, sr)
    if not len(db):
        return None
    loud = np.flatnonzero(db > max(floor_db, float(db.max()) - below_peak_db))
    if not len(loud):
        return None
    return int(loud[0] * n), int(min(len(data), (loud[-1] + 1) * n))


def _prepare_clip(src: Path, dst: Path, sample_rate: int) -> bool:
    """Make a freshly synthesized clip ready to place: mono, 16-bit, at the engine's rate, with
    the silence the engine left before and after the speech taken off (CLIP_LEAD_MS and
    CLIP_TAIL_MS stay), so that its length is the speech's. Engines pad differently, and that
    padding used to count as speech: a clip was sped up to make room for its own silence.
    The tempo is left as it is; placement sets it, once it knows how long the line may take.
    False when the clip can't be read or has no sound."""
    src, dst = Path(src), Path(dst)
    try:
        data, sr = sf.read(str(src), dtype="float32", always_2d=True)
        if sr != sample_rate:
            resampled = dst.with_name(dst.stem + "_rs.wav")
            run_ffmpeg(["ffmpeg", "-y", "-i", str(src), "-ar", str(sample_rate), "-ac", "1",
                        str(resampled)], f"Resampling {src.name}")
            data, sr = sf.read(str(resampled), dtype="float32", always_2d=True)
            _safe_unlink(resampled)
    except Exception as e:
        _LOG.error(f"Could not read {src.name}: {e}")
        return False
    mono = data.mean(axis=1)
    span = _sound_span(mono, sr)
    if span is None:
        return False
    first = max(0, span[0] - int(CLIP_LEAD_MS / 1000.0 * sr))
    last = min(len(mono), span[1] + int(CLIP_TAIL_MS / 1000.0 * sr))
    try:
        sf.write(str(dst), mono[first:last], sr, subtype="PCM_16")
    except Exception as e:
        _LOG.error(f"Could not write {dst.name}: {e}")
        return False
    return True


# A clip must have this much sound to stand for a line, and must not need reading faster than
# CLIP_MAX_LETTERS_PER_S (people speak about 12): faster means the engine stopped early.
CLIP_MIN_SOUND_S = 0.12
CLIP_SILENT_DB = -45.0
CLIP_MAX_LETTERS_PER_S = 25.0


def _clip_problem(path: Path, text: str) -> Optional[str]:
    """Why a synthesized clip can't stand for its line, or None when it can: it has no audio,
    no sound, or too little sound for the words it should say."""
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    except Exception:
        return "no audio"
    db, n = _frame_db(data, sr)
    if not len(db) or float(db.max()) < CLIP_SILENT_DB:
        return "silent"
    sounding = float(np.sum(db > max(-55.0, float(db.max()) - 40.0))) * n / sr
    if sounding < CLIP_MIN_SOUND_S:
        return "silent"
    span = _sound_span(data, sr)
    letters = sum(ch.isalnum() for ch in text)
    if span and letters >= 12 and letters / ((span[1] - span[0]) / sr) > CLIP_MAX_LETTERS_PER_S:
        return "cut short"
    return None


def _clip_ms(path: Path) -> float:
    try:
        return sf.info(str(path)).duration * 1000.0
    except Exception:
        return 0.0


def _play_at(src: Path, dst: Path, speed: float, sample_rate: int) -> None:
    """Write src to dst played `speed` times faster (pitch kept), with a few-ms fade at each
    end so it doesn't click against the silence around it. If FFmpeg can't change the tempo,
    the clip plays as spoken: it runs on a little, but nothing of it is lost."""
    played = False
    if speed > 1.0005:
        stages, rest = [], speed
        while rest > 2.0:
            stages.append("atempo=2.0")
            rest /= 2.0
        stages.append(f"atempo={rest:.4f}")
        try:
            run_ffmpeg(["ffmpeg", "-y", "-i", str(src), "-filter:a", ",".join(stages),
                        "-ar", str(sample_rate), "-ac", "1", "-c:a", "pcm_s16le", str(dst)],
                       f"Tempo for {src.name}")
            played = True
        except (FFmpegError, OSError) as e:
            _LOG.warning(f"⚠️  Couldn't play {src.name} {speed:.2f}× faster ({e}); it plays as "
                         f"spoken")
    if not played:
        shutil.copyfile(str(src), str(dst))
    _apply_micro_fades(dst)


async def _maybe_await(value):
    """Allow an engine's render callback to be either a coroutine (edge) or a plain
    function (piper / xtts / openai)."""
    return await value if inspect.isawaitable(value) else value


async def _prerender_parallel(subs, *, render, text_of, prefix, work_dir, min_bytes,
                              concurrency, engine, desc, media_ms=None):
    """Synthesise every segment up front with bounded concurrency, writing each
    <prefix>_fin_<i>.wav. Network TTS engines spend almost all their wall-time awaiting the
    API, so overlapping those waits is a near-linear speedup. A sync render (OpenAI's
    blocking HTTP call) is offloaded to a worker thread so it doesn't stall the event loop;
    an async render (Edge) is awaited directly. synthesize_timeline's placement pass then
    runs sequentially over the finished files, so drift/anchoring is byte-for-byte unchanged
    — only the waiting overlaps. A per-segment failure is logged and left for the placement
    pass to skip, exactly as in the sequential path."""
    sem = asyncio.Semaphore(max(1, concurrency))
    render_is_async = inspect.iscoroutinefunction(render)
    pbar = tqdm(total=len(subs), desc=f"{desc} ×{concurrency}", unit="segment")

    async def _one(i, sub):
        text = text_of(sub)
        final_file = work_dir / f"{prefix}_fin_{i}.wav"
        if text and not _has_content(final_file, min_bytes):
            start_ms = _sub_start_ms(sub)
            next_start_ms = _sub_start_ms(subs[i + 1]) if i + 1 < len(subs) else None
            target_next = next_start_ms if next_start_ms is not None else media_ms
            target_duration = _dub_target_ms(_sub_end_ms(sub) - start_ms,
                                              start_ms, target_next) / 1000.0
            async with sem:
                try:
                    if render_is_async:
                        await render(i, text, final_file, target_duration)
                    else:
                        await asyncio.to_thread(render, i, text, final_file, target_duration)
                except Exception as e:
                    _LOG.error(f"{engine} segment {i} render error: {e}")
        pbar.update(1)

    try:
        await asyncio.gather(*[_one(i, sub) for i, sub in enumerate(subs)])
    finally:
        pbar.close()


class _VoiceAhead:
    """Voices a cloning engine's lines in a thread of its own, one after another, while
    synthesize_timeline's pass checks and places the lines before them (audit F-02). The
    engine is one model on one GPU, and keeping it busy line after line is the fastest way to
    use it: on an A100, two VoxCPM2 processes voiced fewer lines a minute than one, and two
    threads sharing a model garbled the speech (benchmarks/results/2026-12-20-engines-*.json).
    What goes is the time the model sat idle while the pass checked, cut and placed a clip.

    The pass waits for line i, then takes its clip as it would one from an earlier run, and
    still checks it, voices it again when it fails, shortens it and places it, in order; a
    take it asks for goes to the same engine, which answers one request at a time."""

    def __init__(self, subs, *, render, text_of, prefix, work_dir, min_bytes, media_ms,
                 engine):
        self._subs, self._render, self._text_of = subs, render, text_of
        self._prefix, self._work_dir, self._min_bytes = prefix, work_dir, min_bytes
        self._media_ms, self._engine = media_ms, engine
        self._ready = [threading.Event() for _ in subs]
        self._made: set = set()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"{engine}-ahead", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        failed = 0
        try:
            for i, sub in enumerate(self._subs):
                # Nothing voiced and line after line failing is the engine: the pass, which
                # tries each line again, says so (GIVE_UP_AFTER); this thread stops asking.
                if self._stop.is_set() or (not self._made and failed >= GIVE_UP_AFTER):
                    break
                text = self._text_of(sub)
                final_file = self._work_dir / f"{self._prefix}_fin_{i}.wav"
                if text and not _has_content(final_file, self._min_bytes):
                    onset = _sub_start_ms(sub)
                    nxt = (_sub_start_ms(self._subs[i + 1]) if i + 1 < len(self._subs)
                           else self._media_ms)
                    target = _dub_target_ms(_sub_end_ms(sub) - onset, onset, nxt) / 1000.0
                    try:
                        if (self._render(i, text, final_file, target)
                                and _has_content(final_file, self._min_bytes)):
                            self._made.add(i)
                        else:
                            failed += 1
                    except Exception as e:
                        failed += 1
                        _LOG.warning(f"{self._engine} segment {i}: {e}")
                self._ready[i].set()
        finally:
            for ready in self._ready:
                ready.set()

    async def wait(self, i: int) -> bool:
        """Until line i has been voiced (or the thread has stopped); whether this thread
        made its clip, so the pass gives it the checks a new take gets."""
        if not self._ready[i].is_set():
            await asyncio.to_thread(self._ready[i].wait)
        return i in self._made

    def close(self) -> None:
        self._stop.set()
        self._thread.join()


RENDER_ATTEMPTS = 3      # takes of one line before the run gives up on it, the first included
GIVE_UP_AFTER = 3        # lines failed with none voiced yet: the engine is down, stop there
SHORTEN_ATTEMPTS = 2     # shorter wordings asked for, per line that doesn't fit


class _TimingRun:
    """What one run's placement pass may use besides the engine: `shorten(text, max_chars)`,
    the LLM translator rewording a line that doesn't fit into a shorter one (None when the run
    has no LLM translator); the Whisper model its run-on check loads when faster-whisper isn't
    installed; and, filled in as it goes, the lines it shortened, by index, which process_video
    writes back into the translation and the subtitles."""

    def __init__(self, shorten: Optional[Callable[[str, int], Optional[str]]] = None,
                 whisper_model: str = "base"):
        self.shorten = shorten
        self.whisper_model = whisper_model
        self.shortened: Dict[int, str] = {}
        self.rates: List[float] = []      # characters a second of each line placed


_TIMING = _TimingRun()


def _with_text(sub, text: str):
    """The subtitle `sub` saying `text` instead."""
    if hasattr(sub, "_replace"):
        return sub._replace(text=text)
    from types import SimpleNamespace
    return SimpleNamespace(**{**vars(sub), "text": text})


def write_concat_list(path, entries: Sequence[str]) -> None:
    """Write the list ffmpeg's concat demuxer joins the clips from. An entry is
    "file '<path>'"; inside the quotes ffmpeg reads a ' as the end of the path, so one in the
    path (a video called "They're …") is written as '\\'' and the path stays whole. UTF-8,
    which ffmpeg reads, whatever the locale."""
    lines = []
    for entry in entries:
        if entry.startswith("file '") and entry.endswith("'"):
            entry = "file '" + entry[6:-1].replace("'", "'\\''") + "'"
        lines.append(entry)
    Path(path).write_text("\n".join(lines), encoding="utf-8")


async def synthesize_timeline(subs, *, engine: str, prefix: str, sample_rate: int,
                              work_dir: Path, concat_list: list, temp_files: list,
                              render, text_of, desc: str, unit: str = "segment",
                              min_bytes: int = 1000, quality_gate: bool = False,
                              asr_model=None, gate_lang=None, on_ready=None,
                              media_ms: Optional[float] = None,
                              concurrency: int = 1, enable_stretch: bool = True,
                              check_run_on: bool = False, ahead: bool = False) -> int:
    """Drive one TTS engine across the subtitle timeline (Template Method).

    Every engine shares this loop, and so the same standard: each clip is checked before it is
    used (sound, and enough of it for its words) and voiced again when it fails, up to
    RENDER_ATTEMPTS takes; a line no take voices fails the run instead of leaving a gap. With
    check_run_on (the cloning engines), what a model says after the line is cut off. Each clip
    is then placed by _plan_line at its own tempo or a little faster, a line that doesn't fit
    is shortened by the translator and voiced again (_TIMING), and nothing spoken is cut.
    Duplicating this loop per engine is what let Piper silently miss earlier timing fixes;
    there is exactly one copy of it.

    `render(i, text, final_file, target_duration) -> bool` may be sync or async, and writes
    the line's clip at its natural tempo (_prepare_clip). `on_ready(i, text, final_file,
    target_duration) -> Optional[Dict]` runs after a clip passes its check and before
    placement (XTTS re-rolls a take the quality gate flags there), returning a gate score if
    it computed one. Returns the number of lines placed. With `ahead` (the cloning engines,
    whose render is sync), _VoiceAhead voices the next lines while this pass works.
    """
    # Phase A (opt-in): pre-synthesise every line concurrently. The pass below finds the
    # clips on disk, checks them like any other and places them in order, so only the
    # waiting overlaps.
    if concurrency > 1 and subs:
        await _prerender_parallel(subs, render=render, text_of=text_of, prefix=prefix,
                                  work_dir=work_dir, min_bytes=min_bytes,
                                  concurrency=concurrency, engine=engine, desc=desc,
                                  media_ms=media_ms)

    # The quality gate's ASR when it is on, else one of the run-on check's own. It takes a
    # second or two a line, against tens for a cloned line's synthesis.
    run_on_asr = None
    if check_run_on:
        run_on_asr = asr_model or await asyncio.to_thread(_get_trail_asr,
                                                          _TIMING.whisper_model)
    max_speedup = MAX_SPEEDUP if enable_stretch else 1.0
    scores: List[Dict] = []
    failed: List[Tuple[int, str, str]] = []
    late: List[Tuple[int, float]] = []
    faster: List[float] = []
    generated = 0
    timeline_ms = 0.0          # how long the dub's track is so far
    prev_end: Optional[float] = None
    max_lag = 0.0
    lags: List[float] = []      # each placed line: how much later than its source onset
    gave_up = False

    def _drop(i: int) -> None:
        for path in _line_files(work_dir, i):
            _safe_unlink(path)

    async def _voice(i: int, text: str, final_file: Path, target_duration: float,
                     reuse: bool, fresh: bool = False) -> Optional[str]:
        """Make line i's clip (or take the one on disk, when reuse) and check it; on a failed
        check, voice it again. Returns None once a take passes, else what was wrong. A clip
        on disk that _VoiceAhead has just made (fresh) is cut like a new take."""
        problem = None
        for attempt in range(RENDER_ATTEMPTS):
            if reuse and fresh and run_on_asr is not None and _has_content(final_file,
                                                                              min_bytes):
                await asyncio.to_thread(_cut_trailing_speech, final_file, text,
                                        run_on_asr, gate_lang, i)
            elif not (reuse and _has_content(final_file, min_bytes)):
                try:
                    ok = await _maybe_await(render(i, text, final_file, target_duration))
                except Exception as e:
                    _LOG.error(f"{engine} segment {i} error: {e}")
                    ok = False
                if not ok or not _has_content(final_file, min_bytes):
                    problem = "no audio"
                    _drop(i)
                    reuse = False
                    continue
                if run_on_asr is not None:
                    await asyncio.to_thread(_cut_trailing_speech, final_file, text,
                                            run_on_asr, gate_lang, i)
            problem = _clip_problem(final_file, text)
            if problem is None:
                return None
            if attempt + 1 < RENDER_ATTEMPTS:
                _LOG.warning(f"⚠️  {engine} segment {i}: the clip is {problem}; voicing it again")
            _drop(i)
            reuse = False
        return problem

    voicer = (_VoiceAhead(subs, render=render, text_of=text_of, prefix=prefix,
                          work_dir=work_dir, min_bytes=min_bytes, media_ms=media_ms,
                          engine=engine) if ahead and subs else None)
    try:
        for i, sub in enumerate(tqdm(subs, desc=desc, unit=unit)):
            onset = _sub_start_ms(sub)
            end_ms = _sub_end_ms(sub)
            text = text_of(sub)
            if not text:
                continue
            next_onset = _sub_start_ms(subs[i + 1]) if i + 1 < len(subs) else None
            target_next = next_onset if next_onset is not None else media_ms
            target_duration = _dub_target_ms(end_ms - onset, onset, target_next) / 1000.0
            final_file = work_dir / f"{prefix}_fin_{i}.wav"

            fresh = await voicer.wait(i) if voicer is not None else False
            problem = await _voice(i, text, final_file, target_duration, reuse=True,
                                   fresh=fresh)
            if problem:
                failed.append((i, problem, text))
                # Nothing voiced and line after line failing is the engine, not the lines (a
                # refused key, Edge's 403): trying each remaining line three times only delays
                # the error.
                if generated == 0 and len(failed) >= GIVE_UP_AFTER:
                    gave_up = True
                    break
                continue
            gate_score = on_ready(i, text, final_file, target_duration) if on_ready else None

            clip_ms = _clip_ms(final_file)
            plan = _plan_line(clip_ms, onset, prev_end, next_onset, media_ms, max_speedup)

            # Too long to fit at a natural pace: the translator says it in fewer words, and that
            # is voiced. The take that was there is kept unless the new one is shorter.
            said = sub.text
            attempts = 0
            while (_TIMING.shorten and _worth_shortening(clip_ms, plan)
                   and attempts < SHORTEN_ATTEMPTS):
                attempts += 1
                max_chars = min(len(said) - 1,
                                int(len(said) * NATURAL_SPEEDUP / plan.needed * 0.95))
                if max_chars < 1:
                    break
                try:
                    shorter = await asyncio.to_thread(_TIMING.shorten, said, max_chars)
                except Exception as e:
                    _LOG.warning(f"⚠️  segment {i}: couldn't get a shorter wording ({e})")
                    break
                new_text = text_of(_with_text(sub, shorter)) if shorter else ""
                if not new_text or len(new_text) >= len(text):
                    break
                kept = work_dir / f"{prefix}_keep_{i}.wav"
                shutil.copyfile(str(final_file), str(kept))
                _drop(i)
                if (await _voice(i, new_text, final_file, target_duration, reuse=False) is None
                        and _clip_ms(final_file) < clip_ms):
                    _safe_unlink(kept)
                    _LOG.info(f"📝 segment {i}: {clip_ms / 1000:.1f}s of speech for "
                              f"{(plan.end_ms - plan.start_ms) / 1000:.1f}s; said shorter "
                              f"({len(said)} → {len(shorter)} characters): {shorter}")
                    said, text = shorter, new_text
                    _TIMING.shortened[i] = shorter
                    clip_ms = _clip_ms(final_file)
                    plan = _plan_line(clip_ms, onset, prev_end, next_onset, media_ms, max_speedup)
                    gate_score = None
                else:
                    # Back to the take that was there. What the new wording left behind goes too
                    # (Edge's mp3 of it), or a later run would take it for this line's.
                    _drop(i)
                    shutil.move(str(kept), str(final_file))
                    break

            if clip_ms > 400:
                _TIMING.rates.append(len(text) * 1000.0 / clip_ms)
            if quality_gate:
                scores.append(gate_score if gate_score is not None
                              else score_speech(str(final_file), text, asr_model=asr_model,
                                                lang=gate_lang))

            # ── Silence up to the clip's start, then the clip at its tempo ──
            gap = plan.start_ms - timeline_ms
            if gap >= 1.0:
                sil_file = work_dir / f"{prefix}_sil_{i}.wav"
                if (create_silence_wav(gap / 1000.0, str(sil_file), sample_rate)
                        and sil_file.exists()):
                    concat_list.append(f"file '{sil_file}'")
                    temp_files.append(str(sil_file))
                    timeline_ms += _clip_ms(sil_file)
            placed = work_dir / f"{prefix}_put_{i}.wav"
            _play_at(final_file, placed, plan.speed, sample_rate)
            concat_list.append(f"file '{placed}'")
            temp_files.append(str(placed))
            max_lag = max(max_lag, timeline_ms - onset)
            lags.append(timeline_ms - onset)
            timeline_ms += _clip_ms(placed)
            prev_end = timeline_ms
            generated += 1
            if plan.speed > NATURAL_SPEEDUP + 1e-6:
                faster.append(plan.speed)
            if plan.overrun_ms > 0:
                late.append((i, plan.overrun_ms))

    finally:
        if voicer is not None:
            voicer.close()

    if failed:
        shown = "; ".join(f'line {i + 1} "{t[:40]}" ({why})' for i, why, t in failed[:5])
        more = f" and {len(failed) - 5} more" if len(failed) > 5 else ""
        if generated == 0:
            tried = (f"the first {len(failed)} of the {len(subs)} segments" if gave_up
                     else f"any of the {len(subs)} segments")
            raise TTSError(
                f"{engine} produced no speech for {tried} — the dub would be silent. Check the "
                f"engine's API key / endpoint and try again. ({shown}{more})")
        raise TTSError(
            f"❌ {engine} couldn't voice {len(failed)} of {len(subs)} lines in "
            f"{RENDER_ATTEMPTS} tries: {shown}{more}. The dub would be silent there, so it "
            f"wasn't made. The {generated} lines that worked are kept; running again voices "
            f"only the rest.")

    _LOG.info(f"✓ {engine} generated {generated}/{len(subs)} segments")
    if _TIMING.shortened:
        _LOG.info(f"📝 {len(_TIMING.shortened)} line(s) said in fewer words to fit their time")
    if faster:
        _LOG.info(f"⏩ {len(faster)} line(s) played a little faster to fit "
                  f"(at most {max(faster):.2f}×)")
    for i, over_ms in late:
        tip = "" if _TIMING.shorten else (
            " An LLM translator (openai, anthropic, openrouter) or Ollama would say it in "
            "fewer words.")
        _LOG.warning(f"⚠️  line {i + 1} is {over_ms / 1000:.1f}s longer than its time even at "
                     f"{max_speedup:.2f}×, so the lines after it start late until the next "
                     f"pause.{tip}")
    _log_sync_drift(max_lag, engine)
    if quality_gate:
        log_quality_report(scores, engine)
    if _ACTIVE_METRICS is not None:
        _ACTIVE_METRICS.note_synthesis(
            generated, lags, sum(1 for s in scores if not s["ok"]) if quality_gate else None,
            len(scores))
    return generated


def _fade_ends(data, sr, fade_ms: float = 8.0):
    """Fade the first/last few ms of an audio array in place (declick); returns it."""
    n = int(sr * fade_ms / 1000.0)
    if n > 0 and len(data) > 2 * n:
        ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
        if data.ndim == 1:
            data[:n] *= ramp
            data[-n:] *= ramp[::-1]
        else:
            data[:n] *= ramp[:, None]
            data[-n:] *= ramp[::-1][:, None]
    return data


def _apply_micro_fades(path: Path, fade_ms: float = 8.0):
    """Apply a few-ms fade-in/out in place to remove click/pop discontinuities where
    segments butt against silence or each other in the concatenated track."""
    try:
        data, sr = sf.read(str(path), dtype="float32")
        sf.write(str(path), _fade_ends(data, sr, fade_ms), sr, subtype="PCM_16")
    except Exception as e:
        _LOG.debug(f"micro-fade skipped for {path}: {e}")


def reduce_noise(input_file: str, output_file: str) -> bool:
    if nr is None:
        _LOG.info("noisereduce not installed — skipping source denoising")
        shutil.copy(input_file, output_file)
        return False
    try:
        data, rate = sf.read(input_file, dtype='float32')
        reduced_noise = nr.reduce_noise(y=data, sr=rate, stationary=True, prop_decrease=0.8)
        sf.write(output_file, reduced_noise, rate, subtype='PCM_16')
        return True
    except Exception as e:
        _LOG.warning(f"Noise reduction failed: {e}")
        try:
            sf.write(output_file, *sf.read(input_file))
        except Exception:
            shutil.copy(input_file, output_file)
        return False


def normalize_audio(input_file: str, output_file: str, target_level: float = -20.0) -> bool:
    """Two-pass EBU R128 loudness normalization (measure, then apply with measured stats
    for accurate linear correction). Falls back to single-pass, then to a plain copy."""
    base = f"loudnorm=I={target_level}:TP=-1.5:LRA=11"
    second = base
    try:
        p1 = subprocess.run(
            ["ffmpeg", "-y", "-i", input_file, "-af", base + ":print_format=json",
             "-f", "null", "-"],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        m = re.search(r"\{[\s\S]*\}", p1.stderr or "")
        if m:
            s = json.loads(m.group(0))
            second = (f"{base}:measured_I={s['input_i']}:measured_TP={s['input_tp']}:"
                      f"measured_LRA={s['input_lra']}:measured_thresh={s['input_thresh']}:"
                      f"offset={s['target_offset']}:linear=true")
    except Exception as e:
        _LOG.debug(f"loudnorm measure pass failed, using single-pass: {e}")
    try:
        subprocess.run([
            "ffmpeg", "-y", "-i", input_file, "-af", second,
            "-ar", "44100", "-ac", "1", output_file
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return True
    except Exception as e:
        _LOG.warning(f"Audio normalization failed: {e}")
        shutil.copy(input_file, output_file)
        return False


# Microsoft's Edge speech service refuses (403) requests from edge-tts releases that haven't
# caught up with its latest change, which 7.3.0 did in October 2026. Said once per run.
_EDGE_REFUSED_HINTED = False


def _edge_refused_hint(error: Exception) -> None:
    global _EDGE_REFUSED_HINTED
    if "403" not in str(error) or _EDGE_REFUSED_HINTED:
        return
    _EDGE_REFUSED_HINTED = True
    try:
        from importlib.metadata import version
        installed = f"this is edge-tts {version('edge-tts')}"
    except Exception:
        installed = "this edge-tts may be older"
    _LOG.warning(f"⚠️  Microsoft refused the request (403). Its speech service turns away older "
                 f"edge-tts releases; {installed}, and 7.3.1 or newer works. Upgrade it: "
                 f"{_upgrade_hint('edge-tts>=7.3.1')}")


async def generate_tts_edge(text: str, voice: str, output_file: str,
                            emotion: Optional[str] = None,
                            rate: str = "+0%",
                            has_emotion_support: bool = False) -> bool:
    try:
        if emotion and has_emotion_support and emotion in EMOTION_STYLES:
            communicate = edge_tts.Communicate(text, voice, rate=rate, style=emotion)
        else:
            communicate = edge_tts.Communicate(text, voice, rate=rate)
        await communicate.save(output_file)
        if _has_content(Path(output_file)):
            return True
        _LOG.warning("Edge TTS produced an empty file; retrying")
    except Exception as e:
        _LOG.error(f"Edge TTS failed: {e}")
        _edge_refused_hint(e)
    # Retry once without the emotion style (also covers the empty-output case).
    try:
        communicate = edge_tts.Communicate(text, voice, rate=rate)
        await communicate.save(output_file)
        if _has_content(Path(output_file)):
            return True
    except Exception as e:
        _LOG.debug(f"Edge TTS retry failed: {e}")
    return False


def parallel_translate(segments: List[Dict], target_lang: str, translator_type: str,
                       ollama_model: str, max_workers: int = 4,
                       llm_model: Optional[str] = None,
                       llm_api_key: Optional[str] = None,
                       source_lang: Optional[str] = None) -> List[Dict]:
    def translate_segment(seg_data):
        idx, seg = seg_data
        text = seg['text'].strip()
        if not text:
            return idx, seg
        translated = translate_with_retry(text, target_lang, translator_type, ollama_model,
                                          llm_model=llm_model,
                                          llm_api_key=llm_api_key,
                                          source_lang=source_lang)
        out = {'text': translated, 'start': seg['start'], 'end': seg['end']}
        if 'speaker' in seg:
            out['speaker'] = seg['speaker']
        return idx, out

    results = [None] * len(segments)
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(translate_segment, (i, seg)): i
                   for i, seg in enumerate(segments)}
        for future in tqdm(as_completed(futures), total=len(segments),
                           desc="Translating", unit="segment"):
            try:
                idx, translated_seg = future.result()
                results[idx] = translated_seg
            except Exception as e:
                _LOG.error(f"Translation failed: {e}")
    return [r for r in results if r is not None]


async def synthesize_speech_batch(subs, voice: str, work_dir: Path,
                                  enable_stretch: bool, emotion_detection: bool,
                                  rate_adjust: bool, has_emotion_support: bool = False,
                                  quality_gate: bool = False, asr_model=None,
                                  gate_lang=None, concurrency: int = 1,
                                  speaker_voices: Optional[Dict[str, str]] = None,
                                  media_ms: Optional[float] = None
                                  ) -> Tuple[List[str], List[str]]:
    """Speech via Microsoft Edge voices. Timeline, placement and scoring come from
    synthesize_timeline; this only turns one line of text into one WAV."""
    concat_list, temp_files = [], []
    target_sr = 44100
    emotion_stats: Dict[str, int] = {}

    async def _render(i, txt, final_file, target_duration):
        raw_file = work_dir / f"edge_raw_{i}.mp3"
        wav_file = work_dir / f"edge_cnv_{i}.wav"

        # Per-speaker voice under --diarize. Emotion styling is skipped in that mode: a mapped
        # voice may not support the requested style, and a voice change already carries the turn.
        seg_voice = voice
        if speaker_voices:
            seg_voice = speaker_voices.get(getattr(subs[i], "speaker", None), voice)
        styled = has_emotion_support and not speaker_voices

        emotion = None
        if emotion_detection and styled:
            emotion = detect_emotion(txt)
            if emotion:
                emotion_stats[emotion] = emotion_stats.get(emotion, 0) + 1

        rate = "+0%"
        if rate_adjust and target_duration > 0:
            words = len(txt.split())
            estimated_duration = (words / 150) * 60
            if estimated_duration > 0:
                rate_factor = max(-0.5, min(0.5, (estimated_duration / target_duration) - 1))
                rate = f"{rate_factor * 100:+.0f}%"

        if not _has_content(raw_file):
            if not await generate_tts_edge(txt, seg_voice, str(raw_file), emotion, rate, styled):
                return False
        temp_files.append(str(raw_file))

        if not _has_content(wav_file):
            run_ffmpeg(["ffmpeg", "-y", "-i", str(raw_file),
                        "-ar", str(target_sr), "-ac", "1", str(wav_file)],
                       f"Segment {i} MP3 to WAV conversion")
        temp_files.append(str(wav_file))

        # S0: no noise reduction on clean synthetic speech - stationary NR on a clean
        # TTS signal only risks musical-noise artifacts. Fit straight from the WAV.
        return _prepare_clip(wav_file, final_file, target_sr)

    await synthesize_timeline(
        subs, engine="edge", prefix="edge", sample_rate=target_sr, work_dir=work_dir,
        concat_list=concat_list, temp_files=temp_files, render=_render,
        text_of=lambda s: normalize_tts_text(s.text),
        desc="Edge TTS", unit="sentence", min_bytes=100,
        quality_gate=quality_gate, asr_model=asr_model, gate_lang=gate_lang,
        media_ms=media_ms, concurrency=concurrency, enable_stretch=enable_stretch)

    if emotion_stats:
        _LOG.info(f"🎭 Emotion usage: {emotion_stats}")
    return concat_list, temp_files
def _load_whisper(model_name: str, device: str):
    """openai-whisper on `device`. On Apple's GPU, the model's alignment_heads buffer can't go:
    it is a sparse tensor, which MPS doesn't hold (pytorch/pytorch#141711), and word timing
    reads its indices(). So the model loads on the CPU, everything else moves, and the buffer
    stays behind on the CPU as a plain attribute, sparse, where word timing still finds it."""
    if device != "mps":
        return whisper.load_model(model_name, device=device)
    model = whisper.load_model(model_name, device="cpu")
    heads = model._buffers.pop("alignment_heads", None)
    model.to("mps")
    if heads is not None:
        model.alignment_heads = heads
    return model


def transcribe_on(device: str, transcribe: Callable[[str], Tuple[List[Dict], str]],
                  logger) -> Tuple[List[Dict], str]:
    """`transcribe(device)`, and on Apple's GPU, if that fails, again on the CPU: Whisper on
    MPS is experimental, and a dub shouldn't stop for it."""
    try:
        return transcribe(device)
    except Exception as e:
        if device != "mps":
            raise
        logger.warning(f"⚠️  Whisper failed on Apple's GPU ({str(e)[:160]}); "
                       f"transcribing on the CPU instead")
        return transcribe("cpu")


def _audio_for_faster(path) -> "np.ndarray":
    """The audio as faster-whisper hears it: 16 kHz mono float32, decoded by FFmpeg (through
    openai-whisper's load_audio). faster-whisper decodes a path with PyAV itself, passing
    av.open() a metadata_errors argument that PyAV 19 no longer takes, so with today's PyAV a
    path fails and an array doesn't."""
    if whisper is not None:
        return whisper.load_audio(str(path))
    from faster_whisper import decode_audio
    return decode_audio(str(path))


class _FasterFromAudio:
    """A faster-whisper model whose transcribe() takes a path, as the clip checks call it,
    and hands faster-whisper the decoded audio (see _audio_for_faster)."""

    def __init__(self, model):
        self.model = model

    def transcribe(self, path, **kwargs):
        return self.model.transcribe(_audio_for_faster(path), **kwargs)


def _faster_model_name(model_name: str) -> str:
    """faster-whisper's name for a Whisper model: it calls turbo 'large-v3-turbo'. Pure."""
    return "large-v3-turbo" if model_name == "turbo" else model_name


def _faster_whisper_on_disk(model_name: str) -> bool:
    """Whether faster-whisper has `model_name` in its cache, so it loads with no network."""
    try:
        from faster_whisper.utils import download_model
        download_model(_faster_model_name(model_name), local_files_only=True)
        return True
    except Exception:
        return False


def pick_whisper_backend(cuda: bool, faster_installed: bool, offline: bool = False,
                         faster_cached: bool = False) -> str:
    """What --whisper-backend auto transcribes with: faster-whisper on an NVIDIA GPU when it
    is installed (and, for an --offline run, has the model on disk), else openai-whisper.
    Pure."""
    if cuda and faster_installed and (faster_cached or not offline):
        return "faster"
    return "openai"


def resolve_whisper_backend(args) -> None:
    """Turns --whisper-backend auto into the backend it picks, so the stage signature, the
    log and metrics.json name the one that runs; args.whisper_backend_auto remembers that
    it was picked, so a failing faster-whisper can give way to openai-whisper."""
    args.whisper_backend_auto = args.whisper_backend == "auto"
    if not args.whisper_backend_auto:
        return
    cuda = (getattr(args, "device", "auto") in ("auto", "cuda")
            and torch is not None and torch.cuda.is_available())
    installed = _has_module("faster_whisper")
    offline = bool(getattr(args, "offline", False))
    cached = offline and installed and _faster_whisper_on_disk(args.whisper_model)
    args.whisper_backend = pick_whisper_backend(cuda, installed, offline, cached)


def transcribe_whisper(args, audio_path: str, device: str,
                       logger) -> Tuple[List[Dict], str]:
    """Whisper with the run's model and backend. When auto picked faster-whisper and it
    fails (CTranslate2 without the CUDA libraries it needs, say), openai-whisper transcribes
    instead, and args.whisper_backend says so; a backend asked for by name fails as before."""
    def run(backend: str) -> Tuple[List[Dict], str]:
        return transcribe_on(device, lambda d: transcribe_audio(
            audio_path, args.whisper_model, backend, d, getattr(args, "source_lang", None)),
            logger)

    if args.whisper_backend != "faster" or not getattr(args, "whisper_backend_auto", False):
        return run(args.whisper_backend)
    try:
        return run("faster")
    except Exception as e:
        logger.warning(f"⚠️  faster-whisper failed ({str(e)[:160]}); transcribing with "
                       f"openai-whisper instead")
        args.whisper_backend = "openai"
        return run("openai")


def transcribe_audio(audio_path: str, model_name: str, backend: str,
                     device: str, language: Optional[str] = None) -> Tuple[List[Dict], str]:
    """Transcribe audio and return (segments, detected_language). `segments` is a list
    of dicts each having at least 'start', 'end', 'text' — normalized across backends.
    backend: 'openai' (openai-whisper, default) or 'faster' (faster-whisper). `language`
    (--source-lang) skips Whisper's guess, which can mistake one language for a near one."""
    if backend == "faster":
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            raise RuntimeError("faster-whisper not installed. Run: pip install 'voxa-dub[faster]'")
        if device == "mps":
            device = "cpu"      # CTranslate2, under faster-whisper, has no Apple GPU support
        compute_type = "float16" if device == "cuda" else "int8"
        model = WhisperModel(_faster_model_name(model_name), device=device,
                             compute_type=compute_type)
        # vad_filter drops non-speech regions (music/silence intros) at the source;
        # word_timestamps give an accurate speech onset per segment (see _refine_bounds).
        seg_iter, info = _FasterFromAudio(model).transcribe(
            audio_path, vad_filter=True, word_timestamps=True, language=language)
        segments = []
        for s in seg_iter:
            words = [(w.start, w.end) for w in (getattr(s, "words", None) or [])]
            start, end = _refine_bounds(s.start, s.end, words)
            segments.append({"start": start, "end": end, "text": s.text,
                             "no_speech_prob": getattr(s, "no_speech_prob", 0.0)})
        return segments, getattr(info, "language", "unknown")

    # Default: openai-whisper. Loads a trusted local checkpoint (weights_only scoped).
    with _allow_unsafe_torch_load():
        model = _load_whisper(model_name, device)
    result = model.transcribe(audio_path, fp16=(device == "cuda"), verbose=False,
                              word_timestamps=True, language=language)
    for seg in result["segments"]:
        words = [(w["start"], w["end"]) for w in (seg.get("words") or [])]
        seg["start"], seg["end"] = _refine_bounds(seg["start"], seg["end"], words)
    # openai-whisper segments already carry no_speech_prob for downstream filtering.
    return result["segments"], result.get("language", "unknown")


# ── GigaAM, in its own environment ───────────────────────
# GigaAM-Multilingual-v2 (Sber, MIT) knows 21 languages, and where it does it is far more
# accurate than Whisper: on 150 FLEURS Azerbaijani test sentences it got 6.7% of the words
# wrong where Whisper large-v3 got 21.1% and base 76.4%, and it ran 8 times as fast as
# large-v3 on a laptop CPU. A language it doesn't know is left to Whisper.

_WORD_ENDS_SENTENCE = re.compile(r"[.!?…]+[\"'»”)\]]*$")
_WORD_ENDS_CLAUSE = re.compile(r"[,;:]+[\"'»”)\]]*$")
SPLIT_PAUSE_S = 0.5


def split_at_sentences(segments: List[Dict], max_duration: float = 10.0) -> List[Dict]:
    """GigaAM's pieces, up to 30 s of speech each, as the shorter segments Whisper gives:
    each ends where a sentence does or the speaker pauses, or at a comma once it has run
    for max_duration, so merge_segments_into_sentences can make lines of them. A piece
    without word timings is kept whole. Pure."""
    out: List[Dict] = []
    for seg in segments:
        words = [w for w in (seg.get("words") or []) if str(w[0]).strip()]
        if not words:
            if seg.get("text", "").strip():
                out.append({"start": seg["start"], "end": seg["end"],
                            "text": seg["text"].strip(), "no_speech_prob": 0.0})
            continue
        piece: List = []
        for i, word in enumerate(words):
            piece.append(word)
            text, start, end = str(word[0]).strip(), piece[0][1], word[2]
            gap = words[i + 1][1] - end if i + 1 < len(words) else 0.0
            if (i + 1 == len(words) or _WORD_ENDS_SENTENCE.search(text) or gap > SPLIT_PAUSE_S
                    or (end - start >= max_duration and _WORD_ENDS_CLAUSE.search(text))):
                out.append({"start": float(start), "end": float(end),
                            "text": " ".join(str(w[0]).strip() for w in piece),
                            "no_speech_prob": 0.0})
                piece = []
    return out


def whisper_language(audio_path: str, model_name: str, device: str,
                     windows: int = 3) -> Dict[str, float]:
    """How likely Whisper thinks each language is, over up to `windows` 30-second stretches
    spread across the audio: one stretch, all Whisper's own guess uses, can be a music
    intro."""
    with _allow_unsafe_torch_load():
        model = _load_whisper(model_name, device)
    audio = whisper.load_audio(audio_path)
    step = whisper.audio.N_SAMPLES
    starts = list(range(0, max(len(audio) - step, 0) + 1, step)) or [0]
    if len(starts) > windows:
        starts = [starts[round(i * (len(starts) - 1) / (windows - 1))] for i in range(windows)]
    total: Dict[str, float] = {}
    for start in starts:
        clip = whisper.pad_or_trim(audio[start:start + step])
        mel = whisper.log_mel_spectrogram(clip, n_mels=model.dims.n_mels).to(model.device)
        _, probs = model.detect_language(mel)
        for code, p in probs.items():
            total[code] = total.get(code, 0.0) + p / len(starts)
    return total


# Languages Whisper hears another as, measured: its base model put Azerbaijani FLEURS speech
# at tr 0.54, az 0.43 once Voxa had reduced its noise, and Turkish speech at az 0.00 with
# every model from tiny to turbo. So Turkish with a real chance of Azerbaijani is Azerbaijani.
WHISPER_MISHEARS = {"tr": "az"}
MISHEARD_ABOVE = 0.2


def choose_language(probs: Dict[str, float], known: Sequence[str]) -> str:
    """The language to transcribe in, from what Whisper heard: the likeliest, unless that is
    one Whisper mistakes a language GigaAM knows for, and that language is likely too. Pure."""
    heard = max(probs, key=probs.get)
    meant = WHISPER_MISHEARS.get(heard)
    if heard not in known and meant in known and probs.get(meant, 0.0) >= MISHEARD_ABOVE:
        return meant
    return heard


def _transcriber_problems(args) -> List[str]:
    """Why the transcriber asked for can't run here, if it can't. Pure but for the check."""
    if getattr(args, "whisper_backend", None) != "gigaam" or getattr(args, "subtitles", None):
        return []
    import voxa_engines
    if voxa_engines.is_installed("gigaam"):
        return []
    return ["--whisper-backend gigaam needs GigaAM, which isn't installed — install it once "
            "with: voxa engines install gigaam"]


def transcribe_gigaam(audio_path: str, args, work_dir: Path, device: str,
                      logger, listen_path: Optional[str] = None) -> Tuple[List[Dict], str]:
    """Transcribe with GigaAM, in its own environment, when the video's language is one it
    knows: --source-lang, or else what Whisper hears in `listen_path` (the audio before its
    noise was reduced, which made Whisper's base model hear Azerbaijani as Turkish more
    often). Otherwise with Whisper, as without it."""
    import voxa_engines
    known = voxa_engines.get("gigaam").languages
    language = (getattr(args, "source_lang", None) or "").lower() or None
    guessed = language is None
    if guessed:
        logger.info(f"🌍 Listening for the language with Whisper ({args.whisper_model}), "
                    f"to choose between GigaAM and Whisper...")
        probs = whisper_language(listen_path or audio_path, args.whisper_model, device)
        language = choose_language(probs, known)
        likeliest = sorted(probs, key=probs.get, reverse=True)[:2]
        logger.info("🌍 Whisper hears " + ", ".join(f"'{c}' {probs[c]:.0%}" for c in likeliest)
                    + (f": '{language}', which Whisper can take for '{likeliest[0]}'"
                       if language != likeliest[0] else ""))
    if language not in known:
        logger.warning(f"⚠️  GigaAM doesn't know '{language}'; transcribing with Whisper "
                       f"({args.whisper_model}) instead"
                       + (". If the video is in another language, say which with "
                          "--source-lang" if guessed else ""))
        return transcribe_audio(audio_path, args.whisper_model, "openai", device, language)

    bar = None

    def downloading(done: float) -> None:
        nonlocal bar
        if bar is None:
            logger.info("⬇️  Downloading the GigaAM model (once, about 1.6 GB)...")
            bar = tqdm(total=100, desc="GigaAM model", unit="%")
        bar.update(round(done * 100) - bar.n)

    worker = voxa_engines.Worker("gigaam", log_path=work_dir / "gigaam_worker.log")
    try:
        try:
            info = worker.start(on_progress=downloading,
                                **({"device": d} if (d := engine_device(args, False)) else {}))
        finally:
            if bar is not None:
                bar.close()
        logger.info(f"🎧 GigaAM on {info['device']}, in '{language}'")
        raw_path = work_dir / "gigaam_segments.json"
        worker.request(cmd="transcribe", input=str(audio_path), language=language,
                       output=str(raw_path))
        raw = json.loads(raw_path.read_text("utf-8"))
    finally:
        worker.close()
    return split_at_sentences(raw, args.max_sentence_duration), language


def _refine_bounds(seg_start: float, seg_end: float, words) -> Tuple[float, float]:
    """Tighten a segment to its first/last word onset. Word timestamps are far more
    accurate than Whisper's coarse segment bounds — especially the first segment after a
    non-speech intro, where the segment start is often placed too early (causing the dub
    to begin before the original speech). `words` is a list of (start, end) tuples."""
    if words:
        return words[0][0], words[-1][1]
    return seg_start, seg_end


def filter_nonspeech_segments(segments: List[Dict], threshold: float = 0.6) -> List[Dict]:
    """Drop segments Whisper itself flags as likely non-speech (no_speech_prob > threshold)
    — the music/silence intro it transcribed as phantom text. threshold >= 1.0 disables."""
    if threshold >= 1.0:
        return segments
    kept = [s for s in segments if s.get("no_speech_prob", 0.0) <= threshold]
    dropped = len(segments) - len(kept)
    if dropped:
        _LOG.info(f"🔇 Dropped {dropped} non-speech segment(s) "
                     f"(no_speech_prob > {threshold}) — likely music/intro phantom text")
    return kept


MAX_HEARD_LETTERS_PER_S = 40.0   # people say up to about 20; Whisper's phantoms, hundreds


def drop_unspeakable_segments(segments: List[Dict],
                              limit: float = MAX_HEARD_LETTERS_PER_S) -> List[Dict]:
    """Drop segments with more letters than anyone could say in their time: words Whisper
    made up, not heard. faster-whisper's turbo gave the 10-minute test video four in its last
    1.4 s, 0.02 to 0.08 s long with 9 to 33 letters each ("Theenders nowpack."); the dub then
    had seconds to say in milliseconds, and every line after them started late. A segment of
    three letters or fewer is kept, as a real "Yes." can come with no time of its own."""
    kept, dropped = [], []
    for seg in segments:
        letters = sum(ch.isalpha() for ch in seg.get("text", ""))
        seconds = max(0.0, float(seg["end"]) - float(seg["start"]))
        if letters > 3 and (seconds <= 0 or letters / seconds > limit):
            dropped.append(seg)
        else:
            kept.append(seg)
    if dropped:
        shown = "; ".join(f'"{d["text"].strip()[:30]}"' for d in dropped[:3])
        _LOG.info(f"🔇 Dropped {len(dropped)} segment(s) with more words than their time could "
                  f"hold, which Whisper made up: {shown}")
    return kept


# ─────────────────────────────────────────────
#  Speech quality gate (S1) — measure synthesized segments
# ─────────────────────────────────────────────

_COMPARE_RE = re.compile(r"[^\w\s]", re.UNICODE)
_gate_asr_model = None
_gate_asr_name = None


def _normalize_for_compare(text: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace — for ASR round-trip comparison."""
    return _TTS_WS_RE.sub(" ", _COMPARE_RE.sub(" ", (text or "").lower())).strip()


def _edit_distance(a: List[str], b: List[str]) -> int:
    """Levenshtein distance between two token sequences."""
    m, n = len(a), len(b)
    if m == 0:
        return n
    dp = list(range(n + 1))
    for i in range(1, m + 1):
        prev, dp[0] = dp[0], i
        for j in range(1, n + 1):
            prev, dp[j] = dp[j], min(dp[j] + 1, dp[j - 1] + 1, prev + (a[i - 1] != b[j - 1]))
    return dp[n]


def word_error_rate(reference: str, hypothesis: str) -> float:
    """Token-level WER of an ASR transcript vs the text we asked the TTS to speak.
    A high value flags hallucination / wrong pronunciation / truncation."""
    ref = _normalize_for_compare(reference).split()
    hyp = _normalize_for_compare(hypothesis).split()
    if not ref:
        return 0.0 if not hyp else 1.0
    return _edit_distance(ref, hyp) / len(ref)


def _clipping_ratio(data) -> float:
    return float(np.mean(np.abs(data) >= 0.999)) if len(data) else 0.0


def _silence_ratio(data, thresh: float = 1e-3) -> float:
    return float(np.mean(np.abs(data) < thresh)) if len(data) else 1.0


# The Whisper model a dub transcribes with unless told otherwise, in the CLI and the console.
# On 150 FLEURS sentences in Azerbaijani on a laptop CPU, turbo took 6% longer than small and
# got 22% of the words wrong, where small got 49% and base, ten times quicker, 76%.
DEFAULT_WHISPER_MODEL = "turbo"

# The quality gate listens back with base for the languages Whisper hears well, and with small
# for the rest: on Azerbaijani, base flagged two of four lines that were said right (WER 0.58),
# where small flagged none (0.19), at under three times the time. --gate-model picks one itself.
GATE_WELL_HEARD = frozenset({"ca", "de", "en", "es", "fr", "id", "it", "ja", "ko", "nl", "pl",
                             "pt", "ru", "sv", "tr", "uk", "zh"})


def gate_model_for(target_lang: Optional[str], choice: Optional[str]) -> str:
    """The model the quality gate listens with: the one chosen, or for "auto" (and none) base
    where Whisper hears the language well and small elsewhere. Pure."""
    if choice and choice != "auto":
        return choice
    base = (target_lang or "").lower().split("-")[0]
    return "base" if base in GATE_WELL_HEARD else "small"


def _get_gate_asr(model_name: str = "tiny"):
    """Load a faster-whisper model once for the round-trip check (None if absent).
    A bigger model gives reliable WER for low-resource languages (tiny mis-transcribes
    e.g. Azerbaijani even when the speech is correct → false positives)."""
    global _gate_asr_model, _gate_asr_name
    if _gate_asr_model is not None and _gate_asr_name == model_name:
        return _gate_asr_model
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        _LOG.warning("Quality gate needs faster-whisper (pip install 'voxa-dub[faster]'); "
                        "scoring without ASR round-trip")
        return None
    device = "cuda" if (torch is not None and torch.cuda.is_available()) else "cpu"
    _gate_asr_model = _FasterFromAudio(WhisperModel(
        model_name, device=device, compute_type="float16" if device == "cuda" else "int8"))
    _gate_asr_name = model_name
    return _gate_asr_model


class _WhisperWords:
    """openai-whisper behind the faster-whisper call the clip checks make:
    transcribe(path, language=, word_timestamps=) -> (segments, info), each segment with .text
    and .words, each word with .word, .start and .end."""

    def __init__(self, model):
        self.model = model

    def transcribe(self, path, language=None, word_timestamps=False, **_):
        from types import SimpleNamespace
        result = self.model.transcribe(str(path), language=language, fp16=False,
                                       word_timestamps=word_timestamps,
                                       condition_on_previous_text=False)
        segments = [SimpleNamespace(
            text=seg.get("text", ""),
            words=[SimpleNamespace(word=w["word"], start=w["start"], end=w["end"])
                   for w in seg.get("words") or []])
            for seg in result.get("segments", [])]
        return segments, None


_trail_asr = None
_trail_asr_name = None


def _get_trail_asr(whisper_model: str = "base"):
    """The ASR the run-on check uses to hear where a line's last word ends: faster-whisper's
    small model when it is installed, else openai-whisper's: the one the transcription used,
    but small at least. On a real Turkish dub base found the end of 2 of the 4 lines Chatterbox
    ran on after, small 3 (the fourth it had said wrong), at about 6 s a line on a laptop CPU
    against 20 to 60 s for the line's synthesis. None if no ASR can be had."""
    global _trail_asr, _trail_asr_name
    if _has_module("faster_whisper"):
        return _get_gate_asr("small")
    if whisper is None:
        return None
    if whisper_model in ("tiny", "tiny.en", "base", "base.en"):
        whisper_model = "small"
    if _trail_asr is not None and _trail_asr_name == whisper_model:
        return _trail_asr
    try:
        device = "cuda" if (torch is not None and torch.cuda.is_available()) else "cpu"
        _trail_asr = _WhisperWords(whisper.load_model(whisper_model, device=device))
        _trail_asr_name = whisper_model
    except Exception as e:
        _LOG.warning(f"⚠️  Couldn't load Whisper {whisper_model} to check where lines end ({e}); "
                     f"what an engine says after a line won't be cut")
        return None
    return _trail_asr


def score_speech(audio_path: str, expected_text: str, *, asr_model=None, lang=None,
                 wer_thresh: float = 0.6, clip_thresh: float = 0.02,
                 silence_thresh: float = 0.6) -> Dict:
    """Score one synthesized clip. Returns {ok, reasons, dur, clip, silence, cps[, wer]}.
    Reasons are the failed checks (empty = passed). ASR round-trip is skipped if no model."""
    result: Dict = {"ok": True, "reasons": []}
    try:
        data, sr = sf.read(audio_path, dtype="float32")
    except Exception:
        return {"ok": False, "reasons": ["unreadable"], "wer": 1.0}
    if data.ndim > 1:
        data = data[:, 0]
    dur = len(data) / sr if sr else 0.0
    result["dur"] = round(dur, 2)
    result["clip"] = round(_clipping_ratio(data), 4)
    result["silence"] = round(_silence_ratio(data), 3)
    exp = _normalize_for_compare(expected_text)
    result["cps"] = round(len(exp) / dur, 1) if dur > 0 else 0.0
    if result["clip"] > clip_thresh:
        result["reasons"].append("clipping")
    if result["silence"] > silence_thresh:
        result["reasons"].append("mostly_silence")
    if dur < 0.1:
        result["reasons"].append("too_short")
    if asr_model is not None and exp:
        try:
            segs, _ = asr_model.transcribe(audio_path, language=lang)
            wer = word_error_rate(expected_text, " ".join(s.text for s in segs))
            result["wer"] = round(wer, 2)
            if wer > wer_thresh:
                result["reasons"].append("asr")
        except Exception as e:
            _LOG.debug(f"gate ASR failed: {e}")
    result["ok"] = not result["reasons"]
    return result


def _log_sync_drift(max_drift_ms: float, engine: str):
    """Pillar-0 diagnostic: report the worst point at which a segment was placed later
    than its source onset (accumulated timeline drift). > ~400ms is audibly out of sync."""
    if max_drift_ms > 1:
        level = _LOG.warning if max_drift_ms > 400 else _LOG.info
        level(f"⏱️  {engine}: max sync drift {max_drift_ms:.0f}ms")


def log_quality_report(scores: List[Dict], engine: str):
    """Log a per-job speech-quality summary from collected per-segment scores."""
    if not scores:
        return
    n = len(scores)
    flagged = [s for s in scores if not s["ok"]]
    wers = [s["wer"] for s in scores if "wer" in s]
    avg_wer = f", avg WER {sum(wers) / len(wers):.2f}" if wers else ""
    _LOG.info(f"🔎 Quality report ({engine}): {n} segments, {len(flagged)} flagged{avg_wer}")
    for idx, s in enumerate(scores):
        if not s["ok"]:
            _LOG.info(f"   ⚠️  segment {idx}: {', '.join(s['reasons'])} "
                         f"(dur {s.get('dur')}s, wer {s.get('wer', 'n/a')})")
    if n and len(flagged) / n > 0.10:
        _LOG.warning(f"⚠️  {len(flagged)}/{n} segments flagged — check reference/voice/language")


# ── TTS provider registry ────────────────────────────────────────────────────
# Mirrors LLM_PROVIDERS: each engine is a small adapter that performs its own
# setup (voice lookup / model load / client / language check) and returns
# (concat_list, temp_files). Adding a new engine = one adapter + one registry
# line. Adapters raise TTSError on an unrecoverable setup failure; the dispatch
# in process_video logs it and aborts. All adapters share one signature and are
# async so the dispatch is uniform (edge is natively async; the others simply
# don't await — identical to the previous inline calls).
async def _tts_edge(subs, args, work_dir, video_path, gate_asr, logger):
    if edge_problem():
        raise TTSError("❌ " + edge_problem())
    chosen = getattr(args, "edge_voice", None)
    if chosen:
        voice, has_emotions = chosen, False
        try:
            known = {v["ShortName"]: v for v in await edge_voice_list()}
        except Exception:
            known = {}          # the list couldn't be had: Edge itself will say if it's wrong
        if known and chosen not in known:
            raise TTSError(f"❌ Edge has no voice called {chosen}. The ones for "
                           f"{args.target_lang}: voxa voices --lang {args.target_lang}")
        has_emotions = bool(known.get(chosen, {}).get("StyleList"))
        logger.info(f"🎙️  Chosen: {voice} (Emotions: {'Yes' if has_emotions else 'No'})")
    else:
        logger.info(f"🔎 Finding voice for: {args.target_lang}")
        voice, has_emotions = await get_edge_voice(args.target_lang)
        logger.info(f"🎙️  Selected: {voice} (Emotions: {'Yes' if has_emotions else 'No'})")
    speaker_voices = None
    if getattr(args, "diarize", False):
        pool = await get_edge_voices(args.target_lang)
        configured = _parse_speaker_voices(getattr(args, "speaker_voices", None))
        speaker_voices = _resolve_speaker_voices([s.speaker for s in subs], pool, configured)
        if speaker_voices:
            logger.info(f"🗣️  Per-speaker voices: "
                        f"{', '.join(f'{k}→{v}' for k, v in speaker_voices.items())}")
    return await synthesize_speech_batch(
        subs, voice, work_dir, media_ms=_media_ms(video_path),
        enable_stretch=not args.no_stretch,
        emotion_detection=args.detect_emotion,
        rate_adjust=args.auto_rate,
        has_emotion_support=has_emotions,
        quality_gate=args.quality_gate, asr_model=gate_asr,
        gate_lang=args.target_lang[:2].lower(),
        concurrency=max(1, getattr(args, "tts_workers", 4)),
        speaker_voices=speaker_voices
    )


async def _tts_piper(subs, args, work_dir, video_path, gate_asr, logger):
    logger.info(f"🔎 Loading Piper model for: {args.target_lang}")
    model_path = download_piper_model(args.target_lang, Path.home() / ".piper_models")
    if not model_path:
        raise TTSError(f"No usable Piper voice for '{args.target_lang}' (see the error above)")
    logger.info("🎙️  Using Piper (offline mode)")
    # Per-speaker Piper (--diarize): Piper's pool is one voice per language, so distinct voices come
    # from --speaker-voices, whose values name model files under ~/.piper_models. Unmapped speakers
    # (and a missing model) fall back to the default voice.
    speaker_models = None
    if getattr(args, "diarize", False):
        configured = _parse_speaker_voices(getattr(args, "speaker_voices", None))
        speaker_models = {spk: mp for spk, name in configured.items()
                          if (mp := _resolve_piper_model(name))}
        if speaker_models:
            logger.info("🗣️  Per-speaker Piper voices: "
                        f"{', '.join(f'{k}→{Path(v).stem}' for k, v in speaker_models.items())}")
        else:
            logger.warning("⚠️  --diarize with Piper needs --speaker-voices "
                           "(SPEAKER_00=model.onnx,...); using one voice for all speakers.")
    concat_list, temp_files = [], []
    await generate_piper(subs, model_path, concat_list, temp_files, work_dir,
                   enable_stretch=not args.no_stretch,
                   lang_code=args.target_lang[:2].lower(),
                   quality_gate=args.quality_gate, asr_model=gate_asr,
                   media_ms=_media_ms(video_path), speaker_models=speaker_models)
    return concat_list, temp_files


def _clone_references(subs, args, work_dir, video_path, logger,
                      engine: str) -> Tuple[str, Optional[Dict[str, str]]]:
    """The voice a cloning engine (CLONING_TTS) copies: --voice-sample, or a sample cut
    from the video. Under --diarize also one per speaker, cut from where that speaker talks,
    so every dubbed speaker keeps the original speaker's voice; --speaker-voices values, if
    given, are reference wav paths that override the auto extraction for those speakers."""
    speaker_wav = args.voice_sample
    if not speaker_wav:
        # Auto-extract from source video
        auto_sample = work_dir / "auto_voice_sample.wav"
        if not auto_sample.exists():
            logger.info("🎤 No --voice-sample provided, extracting from source video...")
            if not extract_voice_sample(_voice_source(args, work_dir, video_path),
                                        str(auto_sample)):
                raise TTSError("Failed to extract voice sample")
        speaker_wav = str(auto_sample)
    else:
        if not Path(speaker_wav).exists():
            raise TTSError(f"❌ Voice sample not found: {speaker_wav}")
        logger.info(f"🎤 Using provided voice sample: {speaker_wav}")

    speaker_refs = None
    if getattr(args, "diarize", False):
        speaker_refs = _extract_speaker_samples(_voice_source(args, work_dir, video_path),
                                                subs, work_dir)
        for spk, path in _parse_speaker_voices(getattr(args, "speaker_voices", None)).items():
            if Path(path).exists():
                speaker_refs[spk] = path
        if speaker_refs:
            logger.info(f"🗣️  Per-speaker {engine} references: "
                        f"{', '.join(sorted(speaker_refs))}")
    return speaker_wav, speaker_refs


def engine_device(args, runs_on_mps: bool) -> Optional[str]:
    """The device an engine's worker is asked to load on: None lets it pick (CUDA when there
    is one, else the CPU), unless --device names one; Apple's GPU only for an engine known to
    run on it (Chatterbox, Demucs)."""
    choice = getattr(args, "device", None) or "auto"
    if choice == "cpu":
        return "cpu"
    if choice == "mps":
        return "mps" if runs_on_mps and mps_usable() else "cpu"
    return None


def start_worker(engine_id: str, log_path: Path, device: Optional[str], logger):
    """Start an engine's worker on `device` (None: it picks) and return it with what it said;
    on Apple's GPU, if the model won't load there, again on the CPU. A dub `voxa serve` runs
    uses the server's worker instead (voxa_engines.pool, audit F-03), loaded once for all its
    dubs; if the pool doesn't answer, it starts its own."""
    import voxa_engines
    endpoint = os.environ.get("VOXA_ENGINE_POOL")
    if endpoint and engine_id in ("voxcpm", "chatterbox"):
        from voxa_engines.pool import PoolWorker
        pooled = PoolWorker(engine_id, endpoint, log_path=log_path)
        logger.info(f"♻️  Using the console's {voxa_engines.get(engine_id).label} worker, which "
                    f"stays loaded between dubs (the first loads it, and its first run "
                    f"downloads the model)")
        try:
            return pooled, pooled.start(**({"device": device} if device else {}))
        except voxa_engines.EngineError as e:
            logger.warning(f"⚠️  The console's engine pool didn't answer ({str(e)[:160]}); "
                           f"starting a worker for this dub")
    worker = voxa_engines.Worker(engine_id, log_path=log_path)
    try:
        return worker, worker.start(**({"device": device} if device else {}))
    except voxa_engines.EngineError as e:
        worker.close()
        if device != "mps":
            raise
        logger.warning(f"⚠️  {voxa_engines.get(engine_id).label} wouldn't load on Apple's GPU "
                       f"({str(e)[:160]}); using the CPU")
        worker = voxa_engines.Worker(engine_id, log_path=log_path)
        return worker, worker.start(device="cpu")


async def _tts_xtts(subs, args, work_dir, video_path, gate_asr, logger):
    # ── XTTS voice cloning ───────────────────────────
    lang_code = args.target_lang[:2].lower()
    if lang_code not in XTTS_SUPPORTED_LANGS:
        raise TTSError(f"❌ XTTS does not support language '{lang_code}'. "
                       f"Supported: {sorted(XTTS_SUPPORTED_LANGS)}")
    speaker_wav, speaker_refs = _clone_references(subs, args, work_dir, video_path, logger,
                                                  "XTTS")

    # Load model
    tts_model = load_xtts_model(getattr(args, "device", "auto"))
    if tts_model is None:
        raise TTSError("Failed to load XTTS model")

    concat_list, temp_files = [], []
    await generate_xtts(
        subs, tts_model, speaker_wav, lang_code,
        concat_list, temp_files, work_dir, media_ms=_media_ms(video_path),
        enable_stretch=not args.no_stretch,
        quality_gate=args.quality_gate, asr_model=gate_asr,
        speaker_refs=speaker_refs
    )
    return concat_list, temp_files


def _speech_api_key(args, base_url: Optional[str]) -> Optional[str]:
    """The key speech requests carry. OpenAI's key goes to OpenAI only: a server at
    --openai-tts-base-url gets --openai-tts-api-key (OPENAI_TTS_API_KEY) or no key, since
    OPENAI_API_KEY there would hand a paid key to whatever answers at that address."""
    if base_url:
        return getattr(args, "openai_tts_api_key", None) or None
    return getattr(args, "openai_api_key", None)


async def _tts_openai(subs, args, work_dir, video_path, gate_asr, logger):
    base_url = getattr(args, "openai_tts_base_url", None)
    client = get_openai_client(_speech_api_key(args, base_url), base_url)
    if client is None:
        raise TTSError("OpenAI TTS requires an API key (OPENAI_API_KEY or --openai_api_key), "
                       "or an --openai-tts-base-url pointing at a compatible server")
    where = base_url or "api.openai.com"
    logger.info(f"🎙️  OpenAI TTS: {args.openai_tts_model} / voice '{args.openai_voice}' "
                f"@ {where}")
    style = args.openai_tts_instructions or ""
    if style:
        logger.info(f"🎭 Speech style: {style}")
    conflicts = _detect_pacing_conflicts(style)
    if conflicts:
        logger.warning(f"⚠️  Speech style asks for slower delivery ({', '.join(conflicts)}). "
                       f"The timing guard still applies, so the dub stays anchored to the "
                       f"source — that part of the style will not take effect.")
    speaker_voices = None
    if getattr(args, "diarize", False):
        configured = _parse_speaker_voices(getattr(args, "speaker_voices", None))
        speaker_voices = _resolve_speaker_voices([s.speaker for s in subs],
                                                 OPENAI_TTS_VOICE_POOL, configured)
        if speaker_voices:
            logger.info(f"🗣️  Per-speaker voices: "
                        f"{', '.join(f'{k}→{v}' for k, v in speaker_voices.items())}")
    concat_list, temp_files = [], []
    await generate_openai_tts(
        subs, client, args.openai_voice, args.openai_tts_model,
        args.openai_tts_instructions, args.target_lang[:2].lower(),
        concat_list, temp_files, work_dir, media_ms=_media_ms(video_path),
        enable_stretch=not args.no_stretch,
        quality_gate=args.quality_gate, asr_model=gate_asr,
        emotion_detection=args.detect_emotion,
        concurrency=max(1, getattr(args, "tts_workers", 4)),
        speaker_voices=speaker_voices,
        server_language=args.target_lang[:2].lower() if base_url else None
    )
    log_tts_usage_summary(args.openai_tts_model, getattr(args, "tts_price", None))
    return concat_list, temp_files


def _similar_word(a: str, b: str) -> bool:
    """Two normalized words are the same word, allowing for an ASR's spelling slips. Pure."""
    if a == b:
        return True
    if min(len(a), len(b)) < 3:
        return False
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.75


# A clip that goes on this long after its line's last word has something after it: Chatterbox
# was measured adding 1.5 to 2.9 s of murmur after a pause, which no ASR writes down as words.
RUN_ON_MIN_S = 0.35


def _trailing_speech_cut(words, expected_text: str,
                         clip_s: Optional[float] = None) -> Optional[Tuple[float, List[str]]]:
    """Where to cut a clip that runs on after its line. Some models (Chatterbox) add a few
    words once the line is over, say part of it again, or murmur. The ASR's words (each with
    .word, .start and .end) are walked in order against the line's, allowing the ASR to miss a
    couple, to find where the line's last word is said; if words follow it, or (given clip_s,
    the clip's length) more than RUN_ON_MIN_S of anything, this returns that word's end time
    and the extra words. None when the clip ends with the line, or when its end can't be
    found, so nothing is cut on a guess. Pure."""
    expected = _normalize_for_compare(expected_text).split()
    heard = [(token, w.end) for w in words
             if (token := _normalize_for_compare(getattr(w, "word", "")))]
    if not expected or not heard:
        return None
    j = 0
    for i, (token, end) in enumerate(heard):
        for k in range(j, min(j + 3, len(expected))):
            if _similar_word(token, expected[k]):
                j = k + 1
                break
        if j == len(expected):
            extra = [t for t, _ in heard[i + 1:]]
            if extra or (clip_s is not None and clip_s - end > RUN_ON_MIN_S):
                return end, extra
            return None
    return None


def _run_on_cut_at(data, sr: int, word_end: float) -> int:
    """The sample to cut a clip at, given where the ASR heard its line's last word end. An
    ASR's word ends are rough, so the cut goes where the sound first drops away for 80 ms
    within 0.4 s after it (the pause before whatever comes next; a consonant's closure is
    shorter), and 0.12 s after it when it doesn't. Pure."""
    db, n = _frame_db(data, sr)
    hold = max(1, int(0.08 * sr / n))
    if len(db):
        quiet = float(db.max()) - 30.0
        first, last = int(word_end * sr / n), int((word_end + 0.4) * sr / n)
        for k in range(max(0, first), min(len(db) - hold + 1, last)):
            if np.all(db[k:k + hold] < quiet):
                return min(len(data), k * n + int(0.04 * sr))
    return min(len(data), int((word_end + 0.12) * sr))


def _cut_trailing_speech(path: Path, text: str, asr_model, lang: str, index: int) -> bool:
    """Cut what a TTS model said after `text` from the clip at `path` (see
    _trailing_speech_cut), keeping a short pad and fading out. True when it cut."""
    try:
        segments, _ = asr_model.transcribe(str(path), language=lang, word_timestamps=True)
        words = [w for seg in segments for w in (seg.words or [])]
        clip_s = sf.info(str(path)).duration
    except Exception as e:
        _LOG.debug(f"trailing-speech check failed for segment {index}: {e}")
        return False
    cut = _trailing_speech_cut(words, text, clip_s)
    if cut is None:
        return False
    end, extra = cut
    data, sr = sf.read(str(path), dtype="float32")
    clip = data[:_run_on_cut_at(data, sr, end)]
    fade = min(len(clip), int(0.03 * sr))
    if fade:
        ramp = np.linspace(1.0, 0.0, fade, dtype="float32")
        clip[-fade:] *= ramp[:, None] if clip.ndim > 1 else ramp
    sf.write(str(path), clip, sr, subtype="PCM_16")
    said = f"(\"{' '.join(extra)[:60]}\")" if extra else "(no words, only sound)"
    _LOG.info(f"✂️  segment {index}: cut {len(data) / sr - len(clip) / sr:.1f}s the engine added "
              f"after the line ended {said}")
    return True


def _engine_problems(engine_id: str, target_lang: str) -> List[str]:
    """Why an engine Voxa installs separately (Chatterbox, VoxCPM2) can't dub into
    `target_lang` here, if it can't: it doesn't speak it, or it isn't installed."""
    import voxa_engines
    engine = voxa_engines.get(engine_id)
    name = engine.label.split()[0]
    problems = []
    if (target_lang or "")[:2].lower() not in engine.languages:
        problems.append(f"{name} doesn't speak '{target_lang}' — it covers "
                        f"{', '.join(engine.languages)}; choose another --tts")
    if not voxa_engines.is_installed(engine_id):
        problems.append(f"{name} isn't installed — install it once with: "
                        f"voxa engines install {engine_id}")
    return problems


async def generate_chatterbox(subs, speaker_wav: str, lang_code: str, concat_list: list,
                              temp_files: list, work_dir: Path, enable_stretch: bool,
                              quality_gate: bool = False, asr_model=None,
                              media_ms: Optional[float] = None,
                              speaker_refs: Optional[Dict[str, str]] = None,
                              device: Optional[str] = None):
    """Cloned speech with Chatterbox Multilingual, made by its worker in the engine's own
    environment. The reference is the original speaker, so it's in the source language;
    at Chatterbox's default cfg_weight the dub would keep that language's accent, so it is
    set to 0, as Chatterbox's README advises for cloning across languages."""
    import voxa_engines
    if not os.environ.get("VOXA_ENGINE_POOL"):     # start_worker says when it's shared
        _LOG.info("🔄 Loading Chatterbox (its first run downloads the model)...")
    try:
        worker, info = await asyncio.to_thread(
            start_worker, "chatterbox", work_dir / "chatterbox_worker.log", device, _LOG)
    except voxa_engines.EngineError as e:
        raise TTSError(f"❌ {e}") from e
    sample_rate = info["sample_rate"]
    _LOG.info(f"🎙️  Chatterbox on {info['device']}, cloning from: {speaker_wav}")

    def _render(i, text, final_file, target_duration):
        raw_file = work_dir / f"cbx_raw_{i}.wav"
        reference = speaker_wav
        if speaker_refs:
            reference = speaker_refs.get(getattr(subs[i], "speaker", None), speaker_wav)
        try:
            worker.request(cmd="speak", text=text, language=lang_code, reference=reference,
                           out=str(raw_file), cfg_weight=0.0)
        except voxa_engines.EngineError as e:
            _LOG.warning(f"Chatterbox segment {i}: {e}")
            return False
        if not _has_content(raw_file, 1000):
            return False
        temp_files.append(str(raw_file))
        return _prepare_clip(raw_file, final_file, sample_rate)

    try:
        await synthesize_timeline(
            subs, engine="chatterbox", prefix="cbx", sample_rate=sample_rate,
            work_dir=work_dir, concat_list=concat_list, temp_files=temp_files,
            render=_render, text_of=lambda s: normalize_tts_text(s.text),
            desc="Chatterbox", unit="phrase",
            quality_gate=quality_gate, asr_model=asr_model, gate_lang=lang_code,
            media_ms=media_ms, enable_stretch=enable_stretch, check_run_on=True,
            ahead=True)
    finally:
        worker.close()


async def _tts_chatterbox(subs, args, work_dir, video_path, gate_asr, logger):
    problems = _engine_problems("chatterbox", args.target_lang)
    if problems:
        raise TTSError("❌ " + "\n❌ ".join(problems))
    speaker_wav, speaker_refs = _clone_references(subs, args, work_dir, video_path, logger,
                                                  "Chatterbox")
    _free_ollama(getattr(args, "ollama_model", None), logger)
    concat_list, temp_files = [], []
    await generate_chatterbox(
        subs, speaker_wav, args.target_lang[:2].lower(), concat_list, temp_files, work_dir,
        enable_stretch=not args.no_stretch, quality_gate=args.quality_gate,
        asr_model=gate_asr, media_ms=_media_ms(video_path), speaker_refs=speaker_refs,
        device=engine_device(args, runs_on_mps=True))
    return concat_list, temp_files


def _voxcpm_cpu_estimate(speech_s: float) -> str:
    """How long VoxCPM2 may take on a CPU for `speech_s` seconds of speech, as the range it
    took on a laptop CPU (VOXCPM_CPU_RTF). Pure."""
    def span(seconds: float) -> str:
        if seconds >= 5400:
            return f"{seconds / 3600:.1f} h"
        return f"{max(1, round(seconds / 60))} min"
    low, high = (span(speech_s * rtf) for rtf in VOXCPM_CPU_RTF)
    return f"about {low}" if low == high else f"{low} to {high}"


async def generate_voxcpm(subs, speaker_wav: str, lang_code: str, concat_list: list,
                          temp_files: list, work_dir: Path, enable_stretch: bool,
                          quality_gate: bool = False, asr_model=None,
                          media_ms: Optional[float] = None,
                          speaker_refs: Optional[Dict[str, str]] = None,
                          device: Optional[str] = None):
    """Cloned speech with VoxCPM2, made by its worker in the engine's own environment. It
    reads the language from the text, so `lang_code` is for the quality gate only."""
    import voxa_engines
    if not os.environ.get("VOXA_ENGINE_POOL"):     # start_worker says when it's shared
        _LOG.info("🔄 Loading VoxCPM2 (its first run downloads the model, about 5 GB)...")
    try:
        worker, info = await asyncio.to_thread(
            start_worker, "voxcpm", work_dir / "voxcpm_worker.log", device, _LOG)
    except voxa_engines.EngineError as e:
        raise TTSError(f"❌ {e}") from e
    sample_rate = info["sample_rate"]
    _LOG.info(f"🎙️  VoxCPM2 on {info['device']}, cloning from: {speaker_wav}")
    if info["device"] == "cpu":
        speech_s = sum(max(0, _sub_end_ms(s) - _sub_start_ms(s)) for s in subs) / 1000.0
        low, high = VOXCPM_CPU_RTF
        _LOG.warning(f"⚠️  VoxCPM2 is made for an NVIDIA GPU, and this is a CPU: on a laptop "
                     f"CPU each line took {low}–{high}× its length, so these "
                     f"{speech_s / 60:.1f} minutes of speech may take "
                     f"{_voxcpm_cpu_estimate(speech_s)}.")

    def _render(i, text, final_file, target_duration):
        raw_file = work_dir / f"vcpm_raw_{i}.wav"
        reference = speaker_wav
        if speaker_refs:
            reference = speaker_refs.get(getattr(subs[i], "speaker", None), speaker_wav)
        try:
            worker.request(cmd="speak", text=text, reference=reference, out=str(raw_file))
        except voxa_engines.EngineError as e:
            _LOG.warning(f"VoxCPM2 segment {i}: {e}")
            return False
        if not _has_content(raw_file, 1000):
            return False
        temp_files.append(str(raw_file))
        return _prepare_clip(raw_file, final_file, sample_rate)

    try:
        await synthesize_timeline(
            subs, engine="voxcpm", prefix="vcpm", sample_rate=sample_rate,
            work_dir=work_dir, concat_list=concat_list, temp_files=temp_files,
            render=_render, text_of=lambda s: normalize_tts_text(s.text),
            desc="VoxCPM2", unit="phrase",
            quality_gate=quality_gate, asr_model=asr_model, gate_lang=lang_code,
            media_ms=media_ms, enable_stretch=enable_stretch, check_run_on=True,
            ahead=True)
    finally:
        worker.close()


async def _tts_voxcpm(subs, args, work_dir, video_path, gate_asr, logger):
    problems = _engine_problems("voxcpm", args.target_lang)
    if problems:
        raise TTSError("❌ " + "\n❌ ".join(problems))
    speaker_wav, speaker_refs = _clone_references(subs, args, work_dir, video_path, logger,
                                                  "VoxCPM2")
    _free_ollama(getattr(args, "ollama_model", None), logger)
    concat_list, temp_files = [], []
    await generate_voxcpm(
        subs, speaker_wav, args.target_lang[:2].lower(), concat_list, temp_files, work_dir,
        enable_stretch=not args.no_stretch, quality_gate=args.quality_gate,
        asr_model=gate_asr, media_ms=_media_ms(video_path), speaker_refs=speaker_refs,
        device=engine_device(args, runs_on_mps=False))
    return concat_list, temp_files


TTS_PROVIDERS: Dict[str, Dict] = {
    "chatterbox": {"synthesize": _tts_chatterbox},
    "edge":   {"synthesize": _tts_edge},
    "piper":  {"synthesize": _tts_piper},
    "xtts":   {"synthesize": _tts_xtts},
    "openai": {"synthesize": _tts_openai},
    "gemini": {"synthesize": _tts_gemini},
    "voxcpm": {"synthesize": _tts_voxcpm},
}


def _separation_problems() -> List[str]:
    """Why --separate can't run here, if it can't: Demucs lives in an environment of its own."""
    import voxa_engines
    if voxa_engines.is_installed("demucs"):
        return []
    return ["--separate needs Demucs, which isn't installed — install it once with: "
            "voxa engines install demucs"]


def _separation_hint(error: Exception) -> str:
    """What to do about a failed separation, when it's something the user can fix. Pure."""
    text = str(error).lower()
    if "not enough memory" in text or "out of memory" in text:
        return (". Demucs needs about 2 GB of free memory: close what else is using it "
                "(a model Ollama still holds counts too; `ollama ps` lists them).")
    return "."


def separate_audio(video_path: Path, background: Path, speech: Path, work_dir: Path,
                   logger, ollama_model: Optional[str] = None,
                   device: Optional[str] = None) -> None:
    """Split the original's audio with Demucs, in its own environment, into its speech and
    its background (music, effects, ambience). Ollama keeps the model it translated with in
    memory for minutes, so in a batch the previous video's could leave Demucs short (it did
    on a 14 GB machine); that model is freed first."""
    _free_ollama(ollama_model, logger)
    import voxa_engines
    log_path = work_dir / "demucs_worker.log"
    worker, info = start_worker("demucs", log_path, device, logger)
    mix = work_dir / "separation_input.wav"

    def separate():
        with tqdm(total=100, desc=f"Separating ({info['device']})", unit="%") as bar:
            worker.request(on_progress=lambda done: bar.update(round(done * 100) - bar.n),
                           cmd="separate", input=str(mix), background=str(background),
                           speech=str(speech))
            bar.update(100 - bar.n)

    try:
        run_ffmpeg(["ffmpeg", "-y", "-i", str(video_path), "-vn", "-ac", str(info["channels"]),
                    "-ar", str(info["sample_rate"]), "-acodec", "pcm_s16le", str(mix)],
                   "Audio extraction for separation")
        try:
            separate()
        except voxa_engines.EngineError as e:
            if info.get("device") != "mps":
                raise
            # Apple's GPU is experimental: separate on the CPU rather than not at all.
            logger.warning(f"⚠️  Demucs failed on Apple's GPU ({str(e)[:160]}); "
                           f"separating on the CPU instead")
            worker.close()
            worker, info = start_worker("demucs", log_path, "cpu", logger)
            separate()
    finally:
        worker.close()
        mix.unlink(missing_ok=True)


def _voice_source(args, work_dir: Path, video_path) -> str:
    """Where a cloning reference is cut from: with --separate, the speech Demucs took out of
    the original, which carries its music about 21 dB under the voice instead of at the
    voice's own level; otherwise the video itself."""
    speech = work_dir / "speech.wav"
    if getattr(args, "separate", False) and speech.exists():
        return str(speech)
    return str(video_path)


# Ducking a separated background: how far under the dub it must stay while the dub speaks,
# and how much it may be lowered for that. Between lines it plays at its own level.
DUCK_MARGIN_DB = 10.0
DUCK_MAX_DB = 24.0
_DUCK_FRAME_S = 0.05


def _speech_stretches(voice_db, active_db: float = -45.0,
                      bridge_s: float = 0.5) -> List[Tuple[int, int]]:
    """Where the dub speaks, from its level per 50 ms frame: (first, last) frames over
    active_db, joined across pauses shorter than bridge_s. Pure."""
    stretches: List[List[int]] = []
    for i, level in enumerate(voice_db):
        if level <= active_db:
            continue
        if stretches and i - stretches[-1][1] <= bridge_s / _DUCK_FRAME_S:
            stretches[-1][1] = i
        else:
            stretches.append([i, i])
    return [(first, last) for first, last in stretches]


def _duck_plan(voice_db, bg_db, margin_db: float = DUCK_MARGIN_DB,
               max_duck_db: float = DUCK_MAX_DB,
               active_db: float = -45.0) -> List[Tuple[int, int, float]]:
    """How far to lower the background where the dub speaks, from the two tracks' levels
    per 50 ms frame (dBFS, with their mix volumes applied). In each stretch of speech the
    background's loudest moments (its 90th percentile) are brought margin_db under the dub's
    average level, and no further than max_duck_db. Returns (first, last + 1, gain_db) frame
    ranges with a gain below zero; a background already that far under needs none. Pure."""
    plan = []
    for first, last in _speech_stretches(voice_db, active_db):
        spoken = [voice_db[i] for i in range(first, last + 1) if voice_db[i] > active_db]
        voice = 10 * math.log10(sum(10 ** (v / 10) for v in spoken) / len(spoken))
        under = sorted(bg_db[first:last + 1])
        loudest = under[min(len(under) - 1, int(0.9 * len(under)))] if under else -120.0
        gain = max(-max_duck_db, min(0.0, voice - margin_db - loudest))
        if gain < 0:
            plan.append((first, last + 1, gain))
    return plan


def _duck_curve(plan, frames: int, attack_s: float = 0.2, release_s: float = 0.6):
    """The background's gain in dB per frame for a _duck_plan: down over attack_s before each
    stretch, held through it, back up over release_s after. Where ramps overlap the lower
    gain wins. Pure."""
    curve = np.zeros(frames)
    attack, release = attack_s / _DUCK_FRAME_S, release_s / _DUCK_FRAME_S
    index = np.arange(frames)
    for first, end, gain in plan:
        shape = np.clip(np.minimum((index - (first - attack)) / attack,
                                   ((end + release) - index) / release), 0, 1)
        curve = np.minimum(curve, gain * shape)
    return curve


def _frame_levels(path: Path, volume: float) -> Tuple[List[float], int]:
    """A track's level per 50 ms frame in dBFS, mixed down to mono, with its mix volume."""
    rate = sf.info(str(path)).samplerate
    size = int(rate * _DUCK_FRAME_S)
    offset = 20 * math.log10(max(volume, 1e-6))
    levels = []
    for block in sf.blocks(str(path), blocksize=size, dtype="float32", always_2d=True):
        power = float(np.mean(np.square(block)))
        levels.append(10 * math.log10(power + 1e-12) + offset)
    return levels, rate


def duck_background(background: Path, voice: Path, out: Path, background_volume: float,
                    voice_volume: float) -> Tuple[int, int, float]:
    """Write `background` lowered where it would cover the dub, so the dub stays
    DUCK_MARGIN_DB over it while it speaks. Read and written a block at a time, so an
    hour-long track needs little memory. Returns (stretches lowered, stretches of speech,
    the deepest cut in dB)."""
    voice_db, _ = _frame_levels(voice, voice_volume)
    bg_db, rate = _frame_levels(background, background_volume)
    plan = _duck_plan(voice_db, bg_db)
    stretches = len(_speech_stretches(voice_db))
    curve = _duck_curve(plan, len(bg_db))
    centres = (np.arange(len(curve)) + 0.5) * _DUCK_FRAME_S
    info = sf.info(str(background))
    with sf.SoundFile(str(out), "w", samplerate=rate, channels=info.channels,
                      subtype="PCM_16") as dst:
        done = 0
        for block in sf.blocks(str(background), blocksize=rate * 10, dtype="float32",
                               always_2d=True):
            times = (done + np.arange(len(block))) / rate
            gain = 10 ** (np.interp(times, centres, curve) / 20)
            dst.write(block * gain[:, None].astype(np.float32))
            done += len(block)
    deepest = -min((gain for _, _, gain in plan), default=0.0)
    return len(plan), stretches, deepest


# amix (normalize=1) gives each of its two inputs half of the output, so a dub over a
# background plays at voice_volume / 2. A dub with nothing under it gets the same share: it is
# as loud with --separate as without, and the voice, normalized to -16 LUFS at -1.5 dBTP,
# can't clip (at the whole 1.5 a dub without a bed peaked at +2 dBTP).
_MIX_SHARE = 0.5


# Demucs can leave some of the original voice in the background it separates. In a stretch
# where the original speaks, a background whose level rises and falls with that voice
# (correlation of the two levels at least LEAK_CORRELATION) carries it; one that doesn't, music
# or ambience, is left alone. A background quieter than LEAK_FLOOR_DB can't be heard anyway.
LEAK_CORRELATION = 0.5
LEAK_FLOOR_DB = -60.0
_LEAK_MUTE_DB = 90.0


def _leak_plan(speech_db, bg_db, min_frames: int = 6) -> Tuple[List[Tuple[int, int, float]], int]:
    """The original's spoken stretches in which the background carries its voice, from the
    two separated tracks' levels per 50 ms frame (dBFS). Returns (first, last + 1, gain_db)
    frame ranges that mute those stretches, for _duck_curve, and how many spoken stretches
    there were. Pure."""
    plan = []
    stretches = _speech_stretches(speech_db)
    for first, last in stretches:
        if last + 1 - first < min_frames:
            continue
        voice = np.asarray(speech_db[first:last + 1], dtype=float)
        under = np.asarray(bg_db[first:last + 1], dtype=float)
        level = 10 * math.log10(float(np.mean(10 ** (under / 10))) + 1e-12)
        if level < LEAK_FLOOR_DB or voice.std() < 1e-6 or under.std() < 1e-6:
            continue
        if float(np.corrcoef(voice, under)[0, 1]) >= LEAK_CORRELATION:
            plan.append((first, last + 1, -_LEAK_MUTE_DB))
    return plan, len(stretches)


def gate_vocal_leakage(background: Path, speech: Path,
                       out: Path) -> Optional[Tuple[int, int]]:
    """Write `background` with the stretches where it carries the original's voice muted (see
    _leak_plan), so the original's speech can't be heard in the dub even where Demucs didn't
    take all of it out. Read and written a block at a time. Returns (stretches muted, spoken
    stretches checked), or None when there is no speech track to check it against: then it
    can't be shown to be free of the voice, and isn't written."""
    if not Path(speech).exists():
        return None
    speech_db, _ = _frame_levels(Path(speech), 1.0)
    bg_db, rate = _frame_levels(Path(background), 1.0)
    frames = min(len(speech_db), len(bg_db))
    plan, stretches = _leak_plan(speech_db[:frames], bg_db[:frames])
    if not plan:
        shutil.copyfile(str(background), str(out))
        return 0, stretches
    curve = _duck_curve(plan, len(bg_db), attack_s=0.1, release_s=0.15)
    centres = (np.arange(len(curve)) + 0.5) * _DUCK_FRAME_S
    info = sf.info(str(background))
    with sf.SoundFile(str(out), "w", samplerate=rate, channels=info.channels,
                      subtype="PCM_16") as dst:
        done = 0
        for block in sf.blocks(str(background), blocksize=rate * 10, dtype="float32",
                               always_2d=True):
            times = (done + np.arange(len(block))) / rate
            gain = 10 ** (np.interp(times, centres, curve) / 20)
            dst.write(block * gain[:, None].astype(np.float32))
            done += len(block)
    return len(plan), stretches


def _assemble_final_video(video_path, voiceover_path, output_file,
                          background_volume: float, voice_volume: float,
                          background_path=None) -> None:
    """Put the dub on the copied video, over the original's music and effects when --separate
    split them off (background_path). The original's own sound is never mixed in: it carries
    the speech the dub replaces, and under the dub that was heard wherever the dub paused.
    amix duration=longest (not first): a final line that runs past the background must not be
    truncated. Extracted so the smoke test can exercise the real mux without the pipeline."""
    if background_path is None or background_volume <= 0:
        run_ffmpeg([
            "ffmpeg", "-y", "-i", str(video_path), "-i", str(voiceover_path),
            "-filter_complex", f"[1:a]volume={voice_volume * _MIX_SHARE:g}[fg]",
            "-map", "0:v:0", "-map", "[fg]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", str(output_file)
        ], "Final video assembly")
        return
    run_ffmpeg([
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-i", str(voiceover_path),
        "-i", str(background_path),
        "-filter_complex",
        f"[2:a]volume={background_volume}[bg];[1:a]volume={voice_volume}[fg];"
        f"[bg][fg]amix=inputs=2:duration=longest:dropout_transition=2[mix]",
        "-map", "0:v:0", "-map", "[mix]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        str(output_file)
    ], "Final video assembly")


async def process_video(video_path: str, args, logger: Logger):
    """The pipeline for one video, timed: its steps, memory and speed go to
    <video>_work/metrics.json when it ends, also when it fails."""
    global _ACTIVE_METRICS
    metrics = RunMetrics()
    previous = getattr(logger, "metrics", None)
    previous_active = _ACTIVE_METRICS
    try:
        logger.metrics = metrics
    except AttributeError:
        pass
    _ACTIVE_METRICS = metrics
    status = None
    try:
        status = await _process_video(video_path, args, logger, metrics)
        return status
    finally:
        _ACTIVE_METRICS = previous_active
        try:
            logger.metrics = previous
        except AttributeError:
            pass
        written = metrics.write(status, args)
        if written is not None:
            _LOG.debug(f"metrics: {written}")


async def _process_video(video_path: str, args, logger: Logger, metrics: "RunMetrics"):
    """Main video processing pipeline"""
    video_path = Path(video_path)
    preview = getattr(args, "preview", None)
    if preview:
        try:
            clip = preview_clip(video_path, preview)
        except (OSError, subprocess.CalledProcessError) as e:
            detail = getattr(e, "stderr", b"") or b""
            logger.error(f"❌ Couldn't cut a {preview} s preview of {video_path.name}: "
                         f"{detail.decode('utf-8', 'replace').strip()[-300:] or e}")
            return 1
        logger.info(f"🎬 Preview: the first {preview} s of {video_path.name} ({clip.name})")
        video_path = clip
    video_basename = video_path.stem
    work_dir = Path.cwd() / f"{video_basename}_work"
    work_dir.mkdir(exist_ok=True)
    metrics.work_dir = work_dir
    logger.info(f"📂 Workspace: {work_dir}")
    if getattr(args, "threads_used", None):
        logger.info(f"🧵 Threads: {args.threads_used} ({args.threads_from})")

    state = StateManager(work_dir)
    if not args.resume:
        logger.info("♻️  --no-resume: ignoring previous checkpoint, starting fresh")
        state.state['steps_completed'] = []
        state.save_state()

    # Resume validation: invalidate the checkpoint if the source video changed
    # (guards against reusing stale results for a different video with the same name).
    try:
        vstat = video_path.stat()
        video_sig = f"{vstat.st_size}:{int(vstat.st_mtime)}"
    except OSError:
        video_sig = None
    if video_sig and state.state.get('input_sig') not in (None, video_sig):
        logger.info("🔄 Source video changed since last run — restarting pipeline from scratch")
        state.state['steps_completed'] = []
    if video_sig:
        state.state['input_sig'] = video_sig
        state.save_state()

    audio_wav       = work_dir / "original_audio.wav"
    audio_clean     = work_dir / "audio_clean.wav"
    transcript_json = work_dir / "transcript.json"
    merged_json     = work_dir / "merged_sentences.json"
    translated_json = work_dir / "translated.json"
    srt_file        = work_dir / f"subtitles_{args.target_lang}.srt"
    concat_list_file= work_dir / "concat_list.txt"
    voiceover_wav   = work_dir / "voiceover.wav"
    voiceover_norm  = work_dir / "voiceover_normalized.wav"
    out_dir = Path(args.output_dir) if args.output_dir else Path.cwd()
    out_dir.mkdir(parents=True, exist_ok=True)
    output_file     = out_dir / f"{video_basename}_dubbed_{args.target_lang}.mp4"

    start_time = time.time()

    def _elapsed() -> str:
        return _format_hms(time.time() - start_time)

    # A single long video shows per-step progress but no overall clock; this gives one. A true
    # "time remaining" is left to the per-segment bars, since step cost varies by engine/hardware.
    src_dur = probe_duration(video_path)
    metrics.media_seconds = src_dur or None
    if src_dur:
        logger.info(f"📹 Source media: {_format_hms(src_dur)}")

    # Step 1: Extract audio (only needed for transcription — skipped when subtitles are given)
    using_subtitles = bool(getattr(args, "subtitles", None))
    if using_subtitles:
        logger.info("[1/7] ✓ Audio extraction skipped (using provided subtitles)")
    elif state.is_completed('extract_audio') and audio_wav.exists():
        logger.info("[1/7] ✓ Audio extraction already completed")
    else:
        logger.info("[1/7] Extracting audio...")
        run_ffmpeg([
            "ffmpeg", "-y", "-i", str(video_path),
            "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", str(audio_wav)
        ], "Audio extraction")
        state.mark_completed('extract_audio')

    # Step 2: Audio enhancement (only for transcription — skipped with provided subtitles).
    # With --separate, Demucs splits the original into its speech and its background here
    # instead: Whisper and a cloned voice get the speech alone, and step 7 the background. Over
    # music 12 dB louder than the speech, Whisper's word error rate fell from 32% (it made up
    # the last sentence) to 12%; at equal loudness the two were within a word of each other.
    # It runs with --subtitles too, which need no transcript but still a background.
    background_wav = work_dir / "background.wav"
    speech_wav = work_dir / "speech.wav"
    transcription_sig = stage_signature('transcription', args)
    transcribed = state.is_valid('transcription', transcription_sig) and transcript_json.exists()
    separate = getattr(args, "separate", False)
    if separate:
        if state.is_completed('separation') and background_wav.exists() and speech_wav.exists():
            logger.info("[2/7] ✓ Speech already separated from the music and effects")
        elif _has_audio(video_path) is False:
            logger.info("[2/7] ✓ Separation skipped (the video has no audio track)")
        else:
            logger.info(f"[2/7] ({_elapsed()}) Separating the speech from the music and effects "
                        f"(Demucs; its first run downloads the model)...")
            import voxa_engines
            try:
                separate_audio(video_path, background_wav, speech_wav, work_dir, logger,
                               ollama_model=args.ollama_model,
                               device=engine_device(args, runs_on_mps=True))
            except voxa_engines.EngineError as e:
                logger.error(f"❌ {str(e).rstrip('.')}{_separation_hint(e)} Run again to retry "
                             f"it, or drop --separate.")
                return 1
            state.mark_completed('separation')
        # Whisper hears the speech alone whenever it is about to transcribe. A transcript it
        # already made is kept, so adding --separate to a finished dub only remixes it.
        if speech_wav.exists() and not using_subtitles and not transcribed:
            run_ffmpeg(["ffmpeg", "-y", "-i", str(speech_wav), "-acodec", "pcm_s16le",
                        "-ar", "16000", "-ac", "1", str(audio_clean)], "Speech for transcription")
            state.mark_completed('audio_enhancement')
    elif using_subtitles:
        logger.info("[2/7] ✓ Audio enhancement skipped (using provided subtitles)")
    elif state.is_completed('audio_enhancement') and audio_clean.exists():
        logger.info("[2/7] ✓ Audio enhancement already completed")
    else:
        logger.info("[2/7] Enhancing audio (noise reduction)...")
        reduce_noise(str(audio_wav), str(audio_clean))
        state.mark_completed('audio_enhancement')

    # Step 3: Transcription
    segments = []
    if transcribed:
        logger.info("[3/7] ✓ Transcription already completed")
        with open(transcript_json, 'r', encoding='utf-8') as f:
            segments = json.load(f)
    elif using_subtitles:
        logger.info(f"[3/7] Using provided subtitles: {args.subtitles}")
        try:
            segments = _within(_segments_from_srt(args.subtitles), preview)
        except Exception as e:
            logger.error(f"Could not read --subtitles {args.subtitles}: {e}")
            return 1
        if not segments:
            logger.error(f"--subtitles {args.subtitles} produced no usable cues")
            return 1
        logger.info(f"📄 Loaded {len(segments)} subtitle cues (transcription skipped)")
        with open(transcript_json, 'w', encoding='utf-8') as f:
            json.dump(segments, f, ensure_ascii=False, indent=2)
        state.mark_completed('transcription', transcription_sig)
    else:
        logger.info(f"[3/7] ({_elapsed()}) Transcribing with "
                    + ("GigaAM..." if args.whisper_backend == "gigaam" else
                       f"Whisper ({args.whisper_model}, backend: {args.whisper_backend})..."))
        device = pick_device(getattr(args, "device", "auto"))
        metrics.device = device
        logger.info(f"⚙️  Using device: {device.upper()}"
                    + (" (experimental)" if device == "mps" else ""))
        try:
            if args.whisper_backend == "gigaam":
                segments, detected_lang = transcribe_on(
                    device, lambda d: transcribe_gigaam(
                        str(audio_clean), args, work_dir, d, logger,
                        listen_path=str(audio_clean if separate else audio_wav)), logger)
            else:
                segments, detected_lang = transcribe_whisper(args, str(audio_clean), device,
                                                             logger)
                # faster-whisper may have given way to openai-whisper: record the one that ran.
                transcription_sig = stage_signature('transcription', args)
            logger.info(f"🌍 Detected language: {detected_lang}")
            # Kept for the translation, which a later run may resume without transcribing.
            state.state["source_language"] = detected_lang or None
            with open(transcript_json, 'w', encoding='utf-8') as f:
                json.dump(segments, f, ensure_ascii=False, indent=2)
            state.mark_completed('transcription', transcription_sig)
        except Exception as e:
            logger.error(f"Transcription failed: {e}")
            return 1

    # Transcription hygiene: drop non-speech (music/intro) segments Whisper hallucinated,
    # so the dub doesn't speak over the source's silent/intro sections. Provided subtitles
    # are authoritative, so they are never filtered.
    if not using_subtitles:
        segments = filter_nonspeech_segments(segments, args.no_speech_threshold)
        segments = drop_unspeakable_segments(segments)

    # Step 4: Merge into sentences
    merged_segments = []
    merge_sig = stage_signature('merge_sentences', args)
    if state.is_valid('merge_sentences', merge_sig) and merged_json.exists():
        logger.info("[4/7] ✓ Sentence merging already completed")
        with open(merged_json, 'r', encoding='utf-8') as f:
            merged_segments = json.load(f)
    else:
        # Optional diarization runs here (not on a cached-merge resume): it tags each segment
        # with a speaker so the merge below never splits a sentence across two people. Needs
        # the source audio, so it isn't available with --subtitles (guarded in preflight).
        if getattr(args, "diarize", False):
            logger.info("🗣️  Diarizing speakers (pyannote)...")
            try:
                segments = diarize_segments(str(audio_wav), segments,
                                            num_speakers=args.num_speakers,
                                            min_speakers=getattr(args, "min_speakers", None),
                                            max_speakers=getattr(args, "max_speakers", None),
                                            hf_token=args.hf_token,
                                            device=getattr(args, "device", "auto"))
            except DiarizationError as e:
                logger.error(f"Diarization failed: {e}")
                return 1
            logger.info(f"🗣️  Detected {len({s.get('speaker') for s in segments})} speaker(s)")
        logger.info("[4/7] Merging segments into sentences...")
        merged_segments = merge_segments_into_sentences(segments, args.max_sentence_duration)
        logger.info(f"✨ Merged {len(segments)} segments → {len(merged_segments)} sentences")
        with open(merged_json, 'w', encoding='utf-8') as f:
            json.dump(merged_segments, f, ensure_ascii=False, indent=2)
        state.mark_completed('merge_sentences', merge_sig)

    # Step 5: Translation
    # The lines as they stood before this run, which a dub voiced before the lines it was made
    # from were recorded (synthesized_lines.json) was made from, unless they were changed
    # after it was voiced.
    previous_translation = _read_json_list(translated_json)
    try:
        edited_since_voiced = translated_json.stat().st_mtime > voiceover_norm.stat().st_mtime
    except OSError:
        edited_since_voiced = False
    translated_segments = []
    translation_sig = stage_signature('translation', args)
    given = getattr(args, "translation", None)
    if given:
        try:
            translated_segments = _within(load_translation(given), preview)
        except (OSError, ValueError) as e:
            logger.error(f"❌ Can't use the translation in {given}: {e}")
            return 1
        logger.info(f"[5/7] ✓ Translation given: {len(translated_segments)} lines from {given}")
        with open(translated_json, 'w', encoding='utf-8') as f:
            json.dump(translated_segments, f, ensure_ascii=False, indent=2)
        state.mark_completed('translation', translation_sig)
    elif state.is_valid('translation', translation_sig) and translated_json.exists():
        logger.info("[5/7] ✓ Translation already completed")
        with open(translated_json, 'r', encoding='utf-8') as f:
            translated_segments = json.load(f)
    else:
        _google_refusal(False)
        # The video's language, as given or as transcription heard it, for the translators
        # that otherwise guess it per line.
        source_lang = (getattr(args, "source_lang", None)
                       or state.state.get("source_language") or None)
        logger.info(f"[5/7] ({_elapsed()}) Translating to {args.target_lang} "
                    f"with {args.translator}...")
        glossary = getattr(args, "glossary_terms", None) or []
        to_translate, marks = _protect_segments(merged_segments, glossary)
        if marks:
            logger.info(f"📖 Glossary: {sum(len(t) for _, t in marks.values())} uses of its "
                        f"{len(glossary)} terms are kept as they are")
        if args.translator in LLM_PROVIDERS:
            llm_model = getattr(args, f"{args.translator}_model")
            llm_api_key = getattr(args, f"{args.translator}_api_key")
            logger.info(f"🤖 Context-aware {args.translator} batch translation "
                        f"(model: {llm_model}, batch: {args.llm_batch_size})")
            indexed = [seg for seg in to_translate if seg['text'].strip()]
            texts = [seg['text'].strip() for seg in indexed]
            # SY3: length-budget each line to the time placement gives it, so the dub fits at
            # a natural pace and placement seldom has to play a line faster.
            max_chars = _line_budgets(indexed, getattr(args, "speech_rate_used", None)
                                      or args.speech_rate)
            translated_texts = translate_llm_batch(
                texts, args.target_lang, args.translator, model=llm_model,
                api_key=llm_api_key, batch_size=args.llm_batch_size, max_chars=max_chars,
                style=getattr(args, "translation_prompt", None) or ""
            )
            translated_texts = _apply_translation_fallback(texts, translated_texts, args, logger)
            translated_segments = [
                {'text': tt or seg['text'].strip(), 'start': seg['start'], 'end': seg['end'],
                 **({'speaker': seg['speaker']} if 'speaker' in seg else {})}
                for seg, tt in zip(indexed, translated_texts)
            ]
            log_llm_usage_summary(args.translator, llm_model)
        elif args.translator == "google":
            indexed = [seg for seg in to_translate if seg['text'].strip()]
            texts = [seg['text'].strip() for seg in indexed]
            logger.info(f"🌐 Google, from {google_source(source_lang)}: {len(texts)} lines in "
                        f"{len(google_blocks(texts))} request(s)")
            translated_texts = translate_google_lines(texts, args.target_lang, source_lang,
                                                      args.ollama_model)
            translated_segments = [
                {'text': tt, 'start': seg['start'], 'end': seg['end'],
                 **({'speaker': seg['speaker']} if 'speaker' in seg else {})}
                for seg, tt in zip(indexed, translated_texts)
            ]
        elif args.parallel and len(to_translate) > 10:
            logger.info("🚀 Using parallel translation")
            translated_segments = parallel_translate(
                to_translate, args.target_lang, args.translator,
                args.ollama_model, max_workers=args.workers, source_lang=source_lang
            )
        else:
            translated_segments = []
            for seg in tqdm(to_translate, desc="Translating", unit="segment"):
                text = seg['text'].strip()
                if not text:
                    continue
                translated = translate_with_retry(text, args.target_lang,
                                                  args.translator, args.ollama_model,
                                                  source_lang=source_lang)
                translated_segments.append(
                    {'text': translated, 'start': seg['start'], 'end': seg['end'],
                     **({'speaker': seg['speaker']} if 'speaker' in seg else {})})
        if marks:
            _restore_segments(translated_segments, marks, args, source_lang, logger)
        if args.translator not in LLM_PROVIDERS:
            # Google and Ollama give the source back when they fail. The fallback translator
            # takes those lines, as it does an LLM translator's; it used to back up only those,
            # though the error a failed run stops with told every user to set it.
            source = {(seg['start'], seg['end']): seg['text'].strip() for seg in merged_segments}
            redone = _apply_translation_fallback(
                [source.get((seg['start'], seg['end']), '') for seg in translated_segments],
                [seg['text'] for seg in translated_segments], args, logger)
            for seg, text in zip(translated_segments, redone):
                seg['text'] = text
        _repair_foreign_scripts(merged_segments, translated_segments, args, logger)
        # A failing translator returns the source text, which would otherwise be spoken and
        # reported as a finished dub in the wrong language. Stop before anything is cached,
        # so a re-run tries the translation again.
        untranslated, checked = _untranslated_lines(merged_segments, translated_segments)
        if _translation_unusable(len(untranslated), checked):
            logger.error(
                f"❌ Translation failed: {len(untranslated)}/{checked} lines came back "
                f"untranslated, so the dub would be in the source language. "
                f"{_untranslated_reason(args.translator, args.target_lang)}")
            return 1
        if untranslated:
            shown = "; ".join(f'"{t[:40]}"' for t in untranslated[:3])
            more = " …" if len(untranslated) > 3 else ""
            logger.warning(f"⚠️  {len(untranslated)}/{checked} lines were left as they were "
                           f"(usually names or numbers): {shown}{more}")
        shorten_before_voicing(translated_segments, args, logger)
        with open(translated_json, 'w', encoding='utf-8') as f:
            json.dump(translated_segments, f, ensure_ascii=False, indent=2)
        state.mark_completed('translation', translation_sig)

    # Generate SRT
    _write_line_srt(translated_segments, srt_file)

    # The subtitles to read: the lines above, cut into captions that fit on screen. They are
    # what a subtitle file and a subtitled video carry; the SRT above stays one cue per line
    # spoken, which is what the speech is made from.
    captions = work_dir / f"captions_{args.target_lang}.srt"
    write_srt(caption_cues(translated_segments), captions)
    in_video = getattr(args, "subtitles_in_video", None)

    # Review: stop with the lines translated and nothing voiced, so they can be checked first.
    if getattr(args, "review", False):
        logger.info(f"📝 {len(translated_segments)} lines translated; nothing is voiced yet. "
                    f"Check them, and change any, in {translated_json} (or in the console), "
                    f"then run again without --review.")
        return 0

    # Subtitles-only mode: the subtitles, and with --subtitles-in-video the original video
    # with them and its own sound. No speech.
    if args.subtitles_only:
        final_srt = out_dir / srt_file.name
        if final_srt.resolve() != captions.resolve():
            shutil.copy(str(captions), str(final_srt))
        if in_video:
            subtitled = out_dir / f"{video_basename}_subtitled_{args.target_lang}.mp4"
            logger.info(f"💬 Putting the subtitles in the video ({in_video})...")
            try:
                put_subtitles(video_path, captions, subtitled, in_video, args.target_lang,
                              audio="aac")
            except FFmpegError as e:
                logger.error(f"❌ {e}")
                return 1
            logger.info(f"🎞️  Subtitled video: {subtitled}")
        elapsed_time = time.time() - start_time
        logger.info(f"✅ Subtitles-only completed in {elapsed_time/60:.1f} minutes!")
        logger.info(f"📝 Subtitles: {final_srt}")
        return 0

    # Step 6: Speech synthesis
    if getattr(args, "diarize", False):
        # Build subs straight from the translated segments so the speaker tag survives to
        # synthesis (the SRT has no speaker field). Same content the SRT was written from.
        subs = [Subtitle(i + 1, _seconds_to_subtime(s['start']),
                         _seconds_to_subtime(s['end']), s['text'], s.get('speaker'))
                for i, s in enumerate(translated_segments) if s.get('text', '').strip()]
    else:
        subs = read_srt(srt_file)
    # Each line's clip is kept until what it was made from changes: synthesized_lines.json
    # records that for the last voicing. A dub voiced before it existed was made from the
    # translation as it stood when this run began, unless that was changed after the voicing;
    # if it changed either way, every line is voiced again.
    spoken = [_spoken_line(s) for s in subs]
    lines_file = work_dir / "synthesized_lines.json"
    voiced = _read_json_list(lines_file)
    if voiced is None:
        unchanged = previous_translation == translated_segments and not edited_since_voiced
        voiced = spoken if unchanged else []
    synthesis_sig = stage_signature('synthesis', args)
    if (state.is_valid('synthesis', synthesis_sig) and voiceover_norm.exists()
            and voiced == spoken):
        logger.info("[6/7] ✓ Speech synthesis already completed")
    else:
        # If the last synthesis ran with different parameters (a new language, a different
        # engine, an old pre-signature checkpoint), its per-segment clips are stale and the
        # engine loop would reuse them by filename. Clear them before regenerating. A
        # same-parameter resume keeps its partial clips (the signatures match), apart from
        # those of lines changed since they were voiced.
        if state.signature_of('synthesis') != synthesis_sig:
            cleared = _purge_synthesis_artifacts(work_dir)
            if cleared:
                logger.info(f"🧹 Run parameters changed — cleared {cleared} stale speech "
                            f"file(s) before re-synthesizing")
        else:
            changed = _drop_changed_clips(work_dir, voiced, spoken)
            if changed:
                logger.info(f"✏️  {changed} line(s) changed since they were voiced; voicing "
                            f"those again and keeping the rest")
        state.mark_incomplete('synthesis')
        state.set_signature('synthesis', synthesis_sig)
        # Recorded once the stale clips are gone, so an interrupted run keeps what it made.
        lines_file.write_text(json.dumps(spoken, ensure_ascii=False), encoding="utf-8")
        logger.info(f"[6/7] ({_elapsed()}) Synthesizing speech...")
        gate_asr = _get_gate_asr(args.gate_model) if args.quality_gate else None

        spec = TTS_PROVIDERS.get(args.tts)
        if spec is None:
            logger.error(f"Unknown TTS engine: {args.tts}")
            return 1
        _TIMING.shorten = _line_shortener(args)
        _TIMING.whisper_model = args.whisper_model
        _TIMING.shortened = {}
        _TIMING.rates = []
        try:
            concat_list, temp_files = await spec["synthesize"](
                subs, args, work_dir, video_path, gate_asr, logger)
        except TTSError as exc:
            logger.error(str(exc))
            return 1
        finally:
            # A line said in fewer words is kept that way, also when other lines failed: its
            # clip is kept for the next run, and the subtitles must show what it says.
            if _keep_shortened(_TIMING.shortened, subs, translated_segments, spoken):
                with open(translated_json, 'w', encoding='utf-8') as f:
                    json.dump(translated_segments, f, ensure_ascii=False, indent=2)
                _write_line_srt(translated_segments, srt_file)
                write_srt(caption_cues(translated_segments), captions)
                lines_file.write_text(json.dumps(spoken, ensure_ascii=False), encoding="utf-8")
                if args.translator in LLM_PROVIDERS:
                    log_llm_usage_summary(args.translator,
                                          getattr(args, f"{args.translator}_model"))
            _TIMING.shorten, _TIMING.shortened = None, {}

        if not concat_list:
            logger.error("No audio generated!")
            return 1
        if _TIMING.rates:
            rate = statistics.median(_TIMING.rates)
            record_speech_rate(args.tts, args.target_lang, rate)
            logger.info(f"🗣️  {args.tts} spoke {args.target_lang} at {rate:.1f} characters a "
                        f"second; later dubs budget their lines by how fast it speaks")

        # Verify files
        missing_files = [
            line[6:-1] for line in concat_list
            if line.startswith("file '") and not Path(line[6:-1]).exists()
        ]
        valid_list = concat_list
        if missing_files:
            logger.warning(f"⚠️  {len(missing_files)} audio files missing, removing from list")
            valid_list = [line for line in concat_list
                         if not any(m in line for m in missing_files)]
        write_concat_list(concat_list_file, valid_list)

        logger.info("🔗 Concatenating audio segments...")
        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(concat_list_file), "-c", "copy", str(voiceover_wav)
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

        logger.info("📊 Normalizing audio levels...")
        normalize_audio(str(voiceover_wav), str(voiceover_norm), target_level=-16.0)
        state.mark_completed('synthesis', synthesis_sig)

    # Step 7: Final video assembly
    logger.info(f"[7/7] ({_elapsed()}) Assembling final video...")
    # With --separate the bed is the background step 2 split off: music and effects alone,
    # so they stay at full volume.
    background = background_wav if separate and background_wav.exists() else None
    background_volume = args.background_volume
    if background is None:
        # Without --separate there is no bed at all: the original's sound carries its speech,
        # and under the dub that was heard wherever the dub paused (measured: the original
        # alone, 32 dB down, for the 4.5 s a short line left free).
        if background_volume:
            logger.warning("⚠️  --background-volume is ignored without --separate: the "
                           "original's sound has its speech in it, and that must not be "
                           "heard under the dub. --separate keeps its music and effects.")
        background_volume = 0.0
    else:
        if background_volume is None:
            background_volume = 1.0
        # Demucs can leave some of the voice in the background. Where it did, the background
        # is muted while the original speaks, so no word of it reaches the dub.
        clean = work_dir / "background_clean.wav"
        checked = gate_vocal_leakage(background, speech_wav, clean)
        if checked is None:
            logger.warning("⚠️  The separated speech is missing, so the background can't be "
                           "checked for the original's voice; it is left out of the dub.")
            background, background_volume = None, 0.0
        else:
            muted, stretches = checked
            if muted:
                logger.info(f"🔇 Muted the background in {muted} of the original's {stretches} "
                            f"spoken stretches, where its voice was left in it")
            background = clean
    # At its own level a loud background can cover the dub, so where the dub speaks it is
    # lowered just enough to stay DUCK_MARGIN_DB under it; between lines it plays as it was.
    if background and not getattr(args, "no_duck", False):
        ducked = work_dir / "background_ducked.wav"
        lowered, stretches, deepest = duck_background(
            background, voiceover_norm, ducked, background_volume, args.voice_volume)
        if lowered:
            logger.info(f"🎚️  Lowered the background under {lowered} of the dub's {stretches} "
                        f"spoken stretches (by up to {deepest:.0f} dB), to keep it "
                        f"{DUCK_MARGIN_DB:g} dB under the dub")
        background = ducked
    _assemble_final_video(video_path, voiceover_norm, output_file,
                          background_volume, args.voice_volume, background)
    if in_video:
        logger.info(f"💬 Putting the subtitles in the video ({in_video})...")
        try:
            put_subtitles(output_file, captions, output_file, in_video, args.target_lang)
        except FFmpegError as e:
            logger.error(f"❌ {e}")
            return 1

    if not args.keep_temp:
        logger.info("🧹 Cleaning up temporary files...")
        for pattern in ['*_raw.*', 'silence_*.wav', 'xtts_sil_*.wav', 'speech_*_processed.*',
                        'background_ducked.wav', 'background_clean.wav', '*_put_*.wav',
                        '*_sil_*.wav']:
            for f in work_dir.glob(pattern):
                f.unlink(missing_ok=True)

    elapsed_time = time.time() - start_time
    logger.info(f"✅ Completed in {elapsed_time/60:.1f} minutes!")
    logger.info(f"📹 Output: {output_file}")
    logger.info(f"📁 Working files: {work_dir}")
    return 0


def _format_hms(seconds: float) -> str:
    """Compact human duration: '45s', '6m12s', '1h04m'. Used for batch progress/ETA."""
    s = max(0, int(round(seconds)))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return f"{h}h{m:02d}m"
    if m:
        return f"{m}m{sec:02d}s"
    return f"{sec}s"


def _batch_progress_line(done: int, total: int, failed: int, elapsed: float) -> str:
    """One cross-video progress line with an ETA from the mean wall-time per finished
    video. Plain text — not a rewriting progress bar — so it stays readable in the log
    file and when the output is piped."""
    parts = [f"📊 Batch progress: {done}/{total} videos"]
    if failed:
        parts.append(f"{failed} failed")
    parts.append(f"elapsed {_format_hms(elapsed)}")
    remaining = total - done
    if remaining > 0 and done > 0:
        parts.append(f"~{_format_hms(elapsed / done * remaining)} left")
    return " · ".join(parts)


async def batch_process(video_files: List[str], args, logger: Logger):
    total = len(video_files)
    logger.info(f"🎬 Batch processing {total} videos")
    results = []
    batch_start = time.monotonic()
    for i, video in enumerate(video_files, 1):
        logger.info(f"\n{'='*60}\nProcessing video {i}/{total}: {video}\n{'='*60}\n")
        try:
            result = await process_video(video, args, logger)
            results.append((video, result == 0))
        except Exception as e:
            logger.error(f"Failed to process {video}: {e}")
            results.append((video, False))
        # After each video (except the last, where the summary follows) report overall
        # progress and an ETA for what's left, so a long run is legible without counting
        # banners. One plain line, safe to pipe to a file.
        if i < total:
            failed = sum(1 for _, s in results if not s)
            logger.info(_batch_progress_line(i, total, failed,
                                             time.monotonic() - batch_start))

    success_count = sum(1 for _, s in results if s)
    total_str = _format_hms(time.monotonic() - batch_start)
    logger.info(f"\n{'='*60}\nBATCH SUMMARY\n{'='*60}")
    logger.info(f"✅ Successful: {success_count}/{len(results)} · total {total_str}")
    if success_count < len(results):
        for video, success in results:
            if not success:
                logger.info(f"  ❌ {video}")
    # Non-zero when any video failed, so callers (CI, `voxa serve`) can tell.
    return 0 if success_count == len(results) else 1


async def main():
    parser = argparse.ArgumentParser(
        description=f"Voxa v{__version__} — Professional Video Dubbing",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Basic usage
  python voxa.py video.mp4 --target_lang ru

  # High quality with all enhancements
  python voxa.py video.mp4 --target_lang es --whisper_model large --detect-emotion --auto-rate

  # XTTS voice cloning (clone voice from source video automatically)
  python voxa.py video.mp4 --target_lang ru --tts xtts

  # XTTS with custom voice reference
  python voxa.py video.mp4 --target_lang ru --tts xtts --voice-sample my_voice.wav

  # Batch processing
  python voxa.py video1.mp4 video2.mp4 --target_lang fr --parallel

  # Subtitles only
  python voxa.py video.mp4 --target_lang de --subtitles-only

  # Check the install, then open the browser console
  voxa doctor
  voxa studio
        """
    )

    parser.add_argument("videos", nargs="+",
                        help="Input video file(s), or http(s) URL(s) to download first "
                             "(URLs need the optional 'url' extra: pip install 'voxa-dub[url]')")
    parser.add_argument("--version", action="version", version=f"voxa {__version__}",
                        help="Show the version and exit")
    parser.add_argument("--target_lang", default=None,
                        help="Target language code, e.g. az or en. Without it Voxa dubs into "
                             "Russian, which it warns about; a later release will ask for it")
    parser.add_argument("--output-dir", help="Output directory (default: current directory)")

    parser.add_argument("--whisper_model", default=DEFAULT_WHISPER_MODEL,
                        choices=["tiny", "base", "small", "medium", "large", "turbo"],
                        help=f"Whisper model size (default: {DEFAULT_WHISPER_MODEL})")
    parser.add_argument("--whisper-backend", choices=["openai", "faster", "gigaam", "auto"],
                        default="openai",
                        help="Transcription engine: openai (openai-whisper, default), "
                             "faster (faster-whisper — 2-4x faster; "
                             "pip install 'voxa-dub[faster]'), "
                             "gigaam (GigaAM, far more accurate in the 21 languages it "
                             "knows, Azerbaijani among them; Whisper transcribes the rest; "
                             "voxa engines install gigaam), "
                             "or auto (faster on an NVIDIA GPU when faster-whisper is "
                             "installed, else openai; the console uses it)")
    parser.add_argument("--source-lang", type=str.lower, default=None, metavar="CODE",
                        help="The video's language (az, en, ...), so it isn't guessed: Whisper "
                             "can take one language for a near one, as Azerbaijani for "
                             "Turkish (default: guessed)")
    parser.add_argument("--no-speech-threshold", type=float, default=0.6,
                        help="Drop transcription segments whose no_speech_prob exceeds this "
                             "(0-1) — removes music/intro that Whisper transcribed as phantom "
                             "text. Set 1.0 to disable.")
    parser.add_argument("--quality-gate", action="store_true",
                        help="Score each synthesized segment (ASR round-trip via faster-whisper "
                             "+ artifact/pacing checks) and log a per-job quality report")
    parser.add_argument("--offline", action="store_true",
                        help="Use nothing over the internet: Ollama or a --translation file to "
                             "translate, a local voice (piper, chatterbox, voxcpm, xtts), models "
                             "already on this computer. Stops first if the run would need it")
    parser.add_argument("--threads", type=int, default=None, metavar="N",
                        help="Threads the local models may use (default: the CPU's cores, "
                             "shared among the dubs voxa serve runs at once; an "
                             "OMP_NUM_THREADS you set is kept)")
    parser.add_argument("--gate-model", default="auto",
                        help="faster-whisper model for the quality gate's ASR round-trip "
                             "(default: auto, which is base for languages Whisper hears well "
                             "and small for the rest; or tiny, base, small, medium, large-v3)")

    parser.add_argument("--translator", choices=["google", "ollama"] + sorted(LLM_PROVIDERS),
                        default="google", help="Translation service (default: google)")
    parser.add_argument("--fallback-translator", default=None,
                        choices=["google", "ollama"] + sorted(LLM_PROVIDERS),
                        help="If the primary LLM translator returns most lines untranslated "
                             "(outage or invalid key), re-translate those lines with this one "
                             "(default: none).")
    parser.add_argument("--ollama_model", default="llama3",
                        help="Ollama model for translation (default: llama3)")
    # Per-provider LLM flags (--openai_model/--openai_api_key, --anthropic_model/...).
    for _pname, _pinfo in LLM_PROVIDERS.items():
        parser.add_argument(f"--{_pname}_model", default=_pinfo["default_model"],
                            help=f"{_pname} model (default: {_pinfo['default_model']})")
        parser.add_argument(f"--{_pname}_api_key", default=None,
                            help=f"{_pname} API key (falls back to {_pinfo['env_key']} env var)")
    parser.add_argument("--llm_batch_size", type=int, default=DEFAULT_LLM_BATCH_SIZE,
                        help=f"Subtitle lines translated together per LLM call for context "
                             f"(default: {DEFAULT_LLM_BATCH_SIZE})")
    parser.add_argument("--speech-rate", type=float, default=None,
                        help=f"Assumed speaking rate (chars/second) used to length-budget "
                             f"LLM translations for dub timing (default: how fast the voice "
                             f"spoke the language in your last dubs, else "
                             f"{DEFAULT_SPEECH_RATE_CPS}). "
                             f"Higher = longer translations (faster delivery).")
    parser.add_argument("--glossary", default=None, metavar="FILE",
                        help="Names and terms the translation keeps: one per line, as `term` "
                             "(kept as written) or `source => target`; # starts a comment. "
                             "Each is held out of the translation and put back after it, "
                             "with the target language's suffix (POC'ye in Turkish)")
    parser.add_argument("--translation-prompt", default=None,
                        help="Extra translation style/persona guidance layered on top of the "
                             "built-in LLM prompt (tone, register, domain, brand voice). The "
                             "output format, line count and timing/isochrony rules always stay "
                             "enforced. LLM translators only (e.g. openai/anthropic/openrouter).")
    parser.add_argument("--parallel", action="store_true",
                        help="Translate segments in parallel threads (google/ollama only — "
                             "LLM translators already batch whole blocks in one call)")
    parser.add_argument("--workers", type=int, default=4,
                        help="Number of parallel workers (default: 4)")

    parser.add_argument("--tts", choices=sorted(TTS_PROVIDERS), default="edge",
                        help="TTS engine: edge (online), piper (offline), chatterbox "
                             "(cloning, MIT; install it with `voxa engines install chatterbox`), "
                             "voxcpm (VoxCPM2: cloning in 30 languages, Apache-2.0, made for "
                             "an NVIDIA GPU; `voxa engines install voxcpm`), "
                             "xtts (cloning, non-commercial), openai (multilingual, "
                             "instructable — best for languages the cloning engines can't do, "
                             "e.g. az), gemini (Gemini TTS: over 100 languages, 30 voices, "
                             "needs GEMINI_API_KEY)")
    parser.add_argument("--openai-voice", default="alloy",
                        help="OpenAI TTS voice (alloy, echo, fable, onyx, nova, shimmer, "
                             "ash, ballad, coral, sage, verse)")
    parser.add_argument("--openai-tts-model", default="gpt-4o-mini-tts",
                        help="OpenAI TTS model (default: gpt-4o-mini-tts)")
    parser.add_argument("--openai-tts-base-url", default=os.environ.get("OPENAI_TTS_BASE_URL"),
                        help="Send speech requests to an OpenAI-compatible server instead of "
                             "OpenAI (e.g. http://localhost:8004/v1 for Chatterbox-TTS-Server, "
                             "http://127.0.0.1:3900/v1 for VoiceStudio, or LocalAI). The target "
                             "language is sent with each request. Your OpenAI key isn't: see "
                             "--openai-tts-api-key. Translation still uses OpenAI unless you "
                             "change --translator")
    parser.add_argument("--openai-tts-api-key", default=os.environ.get("OPENAI_TTS_API_KEY"),
                        help="Key for the --openai-tts-base-url server, if it wants one "
                             "(default: OPENAI_TTS_API_KEY). OPENAI_API_KEY is never sent there")
    parser.add_argument("--openai-tts-instructions", default="",
                        help="Speech style for gpt-4o-mini-tts (e.g. 'warm and reassuring; "
                             "documentary tone'). Voxa always appends a locked timing guard "
                             "(steady pace, no added pauses), so an expressive style changes "
                             "delivery without breaking dub sync.")
    parser.add_argument("--gemini-voice", default=DEFAULT_GEMINI_VOICE, metavar="NAME",
                        help=f"Voice for --tts gemini (default: {DEFAULT_GEMINI_VOICE}); "
                             f"`voxa voices --engine gemini` lists them")
    parser.add_argument("--gemini-tts-model", default=DEFAULT_GEMINI_TTS_MODEL, metavar="MODEL",
                        help=f"Model for --tts gemini (default: {DEFAULT_GEMINI_TTS_MODEL}). "
                             f"The key is read from GEMINI_API_KEY")
    parser.add_argument("--voice-sample", type=str, default=None,
                        help="Path to the reference WAV a cloning engine (xtts, chatterbox, "
                             "voxcpm) copies the voice from (optional, auto-extracted from "
                             "the source video if not provided)")
    parser.add_argument("--tts-workers", type=int, default=4,
                        help="Parallel synthesis requests for network TTS engines "
                             "(openai, edge) — most of their time is spent awaiting the API, "
                             "so this is the main speed lever (default: 4). Offline engines "
                             "(piper, xtts) ignore it and stay sequential. Raise it if your "
                             "API tier allows; set 1 to synthesize one segment at a time.")

    parser.add_argument("--no-stretch", action="store_true",
                        help="Never play a line faster. By default a line too long for its "
                             "time is played up to 1.25x faster (and first shortened by an "
                             "LLM translator, when there is one); with this it runs on and "
                             "starts the next lines late instead")
    parser.add_argument("--detect-emotion", action="store_true",
                        help="Expressive delivery: edge TTS voice styles, and for OpenAI TTS "
                             "an LLM tags each line with a delivery direction (A2 T1)")
    parser.add_argument("--auto-rate", action="store_true",
                        help="Auto adjust TTS rate")
    parser.add_argument("--separate", action="store_true",
                        help="Take the speech out of the original and keep its music and "
                             "effects under the dub at full volume, instead of the whole "
                             "original as a faint bed; Whisper and a cloned voice get the "
                             "speech alone. Needs Demucs, which Voxa installs "
                             "separately: voxa engines install demucs (the licence of its "
                             "weights is unclear, see NOTICE.md)")
    parser.add_argument("--no-duck", action="store_true",
                        help="With --separate, keep the background at one level. By default "
                             "it is lowered where it would cover the dub, so it stays 10 dB "
                             "under the dub while the dub speaks")
    parser.add_argument("--background-volume", type=float, default=None,
                        help="With --separate, the volume of the original's music and effects "
                             "under the dub (0.0-1.0, default: 1.0). Without --separate the "
                             "original's sound isn't used at all: its speech would be heard "
                             "under the dub")
    parser.add_argument("--voice-volume", type=float, default=1.5,
                        help="Dubbed voice volume (0.0-2.0, default: 1.5)")

    parser.add_argument("--max_sentence_duration", type=float, default=10.0,
                        help="Max sentence duration in seconds (default: 10.0)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print what this run would do — engines, models, output path and "
                             "which cached steps it would reuse — then exit without writing "
                             "anything or downloading a model.")
    parser.add_argument("--keep-temp", action="store_true",
                        help="Keep temporary files")
    parser.add_argument("--subtitles-only", action="store_true",
                        help="Generate only subtitles")
    parser.add_argument("--subtitles-in-video", choices=["soft", "hard"], default=None,
                        help="Put the translated subtitles in the output video: soft, a track "
                             "players can turn on and off (quick); hard, drawn onto the "
                             "picture, for players and sites that show no tracks (the video "
                             "is encoded again, which takes a while). With --subtitles-only, "
                             "the original video gets them, with its own sound.")
    parser.add_argument("--subtitles", default=None, metavar="SRT",
                        help="Use this source-language .srt instead of transcribing the video "
                             "(skips Whisper). Handy for re-dubbing with hand-corrected "
                             "captions, or when accurate subtitles already exist. The lines "
                             "are still translated and spoken.")
    parser.add_argument("--review", action="store_true",
                        help="Stop once the lines are translated, before any speech is made, so "
                             "they can be checked and changed first (in <video>_work/"
                             "translated.json, or in the console). Running again without "
                             "--review voices them; after that, a changed line is voiced again "
                             "on its own.")
    parser.add_argument("--translation", default=None, metavar="FILE",
                        help="Speak these translated lines instead of translating: an .srt, or "
                             "a JSON list of {start, end, text} in seconds, as <video>_work/"
                             "translated.json holds them. A line left empty stays silent.")
    parser.add_argument("--preview", nargs="?", type=int, const=PREVIEW_SECONDS, default=None,
                        metavar="SECONDS",
                        help=f"Dub only the first {PREVIEW_SECONDS} seconds (or SECONDS, "
                             f"{PREVIEW_RANGE[0]}-{PREVIEW_RANGE[1]}), to hear the voice and "
                             "the translation before dubbing it all. It has a work dir and an "
                             "output of its own: <video>.preview20s_dubbed_<lang>.mp4.")
    parser.add_argument("--diarize", action="store_true",
                        help="Detect who speaks when (pyannote) and give each speaker their own "
                             "voice on Edge and OpenAI TTS. Needs the 'diarize' extra and a "
                             "Hugging Face token (HF_TOKEN).")
    parser.add_argument("--num-speakers", type=int, default=None, metavar="N",
                        help="Hint the exact number of speakers for --diarize (optional; "
                             "improves accuracy when you know it).")
    parser.add_argument("--min-speakers", type=int, default=None, metavar="N",
                        help="Lower bound on the speaker count for --diarize (ignored when "
                             "--num-speakers is set).")
    parser.add_argument("--max-speakers", type=int, default=None, metavar="N",
                        help="Upper bound on the speaker count for --diarize — curbs "
                             "over-splitting when the exact count is unknown (ignored when "
                             "--num-speakers is set).")
    parser.add_argument("--device", choices=DEVICES, default="auto",
                        help="Where Whisper and the local models run: auto (a CUDA GPU when "
                             "there is one, else the CPU), cpu, cuda, or mps, Apple's GPU, "
                             "which is experimental: each model falls back to the CPU if it "
                             "fails there, and XTTS, VoxCPM2 and faster-whisper stay on it.")
    parser.add_argument("--edge-voice", default=None, metavar="NAME",
                        help="The Edge voice to speak with, e.g. az-AZ-BanuNeural, instead of "
                             "the one Voxa picks for the language. List them with: voxa voices "
                             "--lang az")
    parser.add_argument("--speaker-voices", default=None, metavar="SPEC",
                        help="Pin a voice per speaker for --diarize, e.g. "
                             "'SPEAKER_00=en-US-GuyNeural,SPEAKER_01=en-US-JennyNeural'. Values "
                             "are engine voices for Edge/OpenAI, model files for Piper, or "
                             "reference wavs for XTTS. Unlisted speakers keep the automatic voice.")
    parser.add_argument("--hf-token", default=None,
                        help="Hugging Face token for --diarize (falls back to the HF_TOKEN env "
                             "var). Accept the model terms on its Hugging Face page first.")
    parser.add_argument("--verbose", action="store_true",
                        help="Enable verbose (DEBUG-level) logging")
    parser.add_argument("--log-format", choices=["plain", "json"], default="plain",
                        help="Log output format (default: plain)")
    parser.add_argument("--config", default=None,
                        help="JSON config file providing default option values "
                             "(argparse dest names, e.g. {\"translator\": \"openai\"})")
    parser.add_argument("--llm-prices", default=None,
                        help="JSON of model->[input, output] USD per 1M tokens, for the "
                             "translation cost estimate, e.g. '{\"gpt-5\": [1.25, 10]}'. Usually "
                             "set once in a --config file.")
    parser.add_argument("--tts-price", type=float, default=None, metavar="USD",
                        help="USD per 1M characters for OpenAI TTS, for the speech cost estimate "
                             "(usage is always reported; the price is your plan's).")
    parser.add_argument("--env-file", default=default_env_file(),
                        help="Path to a .env file with API keys (default: .env, or the one in "
                             "VOXA_HOME)")
    parser.add_argument("--resume", action=argparse.BooleanOptionalAction, default=True,
                        help="Resume from checkpoint (use --no-resume to force a fresh run)")

    # First pass: peek at --config so its values become argparse defaults
    # (explicit CLI flags still override them on the final parse).
    pre_args, _ = parser.parse_known_args()
    if pre_args.config:
        cfg = load_config_defaults(pre_args.config)
        known = {a.dest for a in parser._actions}
        parser.set_defaults(**{k: v for k, v in cfg.items() if k in known})
    args = parser.parse_args()
    if not args.target_lang:
        print("⚠️  No --target_lang given, so this dubs into Russian (ru). Name the language, "
              "e.g. --target_lang az: a later release will ask for it.", file=sys.stderr)
        args.target_lang = "ru"
    args.gate_model = gate_model_for(args.target_lang, args.gate_model)
    # The speaking rate the lines are budgeted by: as given, else as the voice has spoken the
    # language in earlier dubs (audit F-06). The stage signature keeps the given or default
    # rate, so a rate learnt anew doesn't translate a finished video again.
    args.speech_rate_given = args.speech_rate is not None
    if not args.speech_rate_given:
        args.speech_rate = DEFAULT_SPEECH_RATE_CPS
    args.speech_rate_used = (args.speech_rate if args.speech_rate_given else
                             learnt_speech_rate(args.tts, args.target_lang) or args.speech_rate)
    if args.threads is not None and args.threads < 1:
        print("❌ --threads must be 1 or more.", file=sys.stderr)
        return 1
    args.threads_used, args.threads_from = apply_thread_budget(args.threads)
    if args.offline:
        # Hugging Face and the update check would otherwise go to the network.
        for name in OFFLINE_ENV:
            os.environ.setdefault(name, "1")

    # Merge any operator-supplied prices (a JSON string on the CLI, or an object from --config)
    # so the usage summary can estimate translation cost for the models they actually use.
    LLM_PRICING.update(_parse_llm_prices(getattr(args, "llm_prices", None)))

    # Load API keys / settings from a .env file (existing env vars take precedence).
    load_dotenv(args.env_file)

    # Ensure runtime dependencies are present, then apply library patches.
    if not _check_runtime_deps():
        return 1
    _apply_runtime_patches()
    resolve_whisper_backend(args)

    # Fail fast if an LLM translator is selected but no API key is available. A dry run
    # reports this in its plan instead, so every problem surfaces in one pass.
    if args.translator in LLM_PROVIDERS and not args.dry_run:
        _pinfo = LLM_PROVIDERS[args.translator]
        _key = getattr(args, f"{args.translator}_api_key") or os.environ.get(_pinfo["env_key"])
        if not _key:
            print(f"❌ {args.translator} translator selected but no API key found.\n"
                  f"   Set {_pinfo['env_key']} or pass --{args.translator}_api_key.")
            return 1

    # --parallel is only wired into the google/ollama path; say so instead of silently
    # ignoring it (LLM translators take the batch branch before --parallel is consulted).
    if args.parallel and args.translator in LLM_PROVIDERS:
        print(f"ℹ️  --parallel is ignored with the {args.translator} translator: "
              f"lines are already translated in context-aware batches.")

    # Fail fast if OpenAI TTS is selected with neither a key nor a self-hosted endpoint.
    if (args.tts == "openai" and not args.dry_run
            and not (args.openai_api_key or os.environ.get("OPENAI_API_KEY"))
            and not args.openai_tts_base_url):
        print("❌ OpenAI TTS selected but no API key found.\n"
              "   Set OPENAI_API_KEY or pass --openai_api_key,\n"
              "   or point --openai-tts-base-url at a compatible server (no key needed).")
        return 1

    if args.tts == "gemini" and not args.dry_run and not gemini_api_key():
        print("❌ Gemini TTS selected but no API key found.\n"
              "   Set GEMINI_API_KEY (make one at aistudio.google.com/apikey).")
        return 1
    if (args.tts == "edge" and not args.dry_run and not args.subtitles_only
            and edge_problem()):
        print("❌ " + edge_problem())
        return 1

    # Chatterbox and VoxCPM2 run in environments of their own: check the engine is installed
    # and speaks the language before minutes of transcription and translation, not after.
    if args.tts in ENGINE_TTS and not args.dry_run:
        problems = _engine_problems(args.tts, args.target_lang)
        if problems:
            print("❌ " + "\n❌ ".join(problems))
            return 1
    if args.separate and not args.dry_run and _separation_problems():
        print("❌ " + _separation_problems()[0])
        return 1
    if args.offline and not args.dry_run and offline_problems(args):
        print("❌ " + "\n❌ ".join(offline_problems(args)))
        return 1
    if not args.dry_run and _transcriber_problems(args):
        print("❌ " + _transcriber_problems(args)[0])
        return 1

    # Preflight: fail before creating a workspace or loading a model, so a typo in a
    # filename or a missing FFmpeg produces a readable error and leaves no stray folder.
    if not _check_external_tools():
        return 1

    # Resolve URL inputs to local files (optional yt-dlp feature). Downloading is a real
    # action with side effects, so a dry run never does it — it reports the pending download
    # in the plan instead (and flags a missing yt-dlp as a blocker).
    if not args.dry_run and any(_looks_like_url(v) for v in args.videos):
        try:
            args.videos = _resolve_video_inputs(args.videos, Path.cwd())
        except VideoDownloadError as e:
            print(f"❌ {e}")
            return 1

    if not _check_input_videos(args.videos):
        return 1
    if args.subtitles and not args.dry_run and not Path(args.subtitles).exists():
        print(f"❌ Subtitles file not found: {args.subtitles}")
        return 1
    if args.preview is not None and not PREVIEW_RANGE[0] <= args.preview <= PREVIEW_RANGE[1]:
        print(f"❌ --preview takes {PREVIEW_RANGE[0]} to {PREVIEW_RANGE[1]} seconds.")
        return 1
    if args.glossary:
        try:
            args.glossary_terms = load_glossary(args.glossary)
        except OSError:
            print(f"❌ Glossary file not found: {args.glossary}")
            return 1
        except UnicodeDecodeError:
            print(f"❌ The glossary {args.glossary} isn't UTF-8 text")
            return 1
    if args.translation and not args.dry_run:
        if len(args.videos) > 1:
            print("❌ --translation holds the lines of one video; give it one video at a time.")
            return 1
        try:
            load_translation(args.translation)
        except OSError:
            print(f"❌ Translation file not found: {args.translation}")
            return 1
        except ValueError as e:
            print(f"❌ Can't use the translation in {args.translation}: {e}")
            return 1
    if not args.dry_run:
        silent = [problem for video in args.videos
                  for problem in _silent_video_problems(Path(video).name, args,
                                                        _has_audio(video))]
        for problem in silent:
            print(f"❌ {problem}")
        if silent:
            return 1
    if args.diarize and not args.dry_run:
        if args.subtitles:
            print("❌ --diarize can't be combined with --subtitles yet (it needs the audio).")
            return 1
        if not _pyannote_available():
            print(f"❌ {_PYANNOTE_HINT}")
            return 1

    # --dry-run reports and exits here, before anything is created: the workspace and its
    # log file are made just below, so short-circuiting later would still leave a directory
    # behind and make "nothing was written" untrue.
    if args.dry_run:
        out_dir = Path(args.output_dir) if args.output_dir else Path.cwd()
        blockers = plan_blockers(args)
        for index, video in enumerate(args.videos):
            if index:
                print()
            if _looks_like_url(video):
                print(f"input        {video}")
                how = "directly" if direct_source(video) else "with yt-dlp"
                print(f"  ↓ would download {how}, then run the pipeline on the result")
                print("  (output path, duration and cached-step reuse are known only after "
                      "the download)")
                continue
            source = Path(video)
            stem = f"{source.stem}.preview{args.preview}s" if args.preview else source.stem
            plan_dir = Path.cwd() / f"{stem}_work"
            plan = build_run_plan(
                source.name, args,
                work_dir=plan_dir,
                output_file=out_dir / f"{stem}_dubbed_{args.target_lang}.mp4",
                duration=_within_length(probe_duration(source), args.preview),
                reusable=reusable_stages(StateManager(plan_dir), args),
                blockers=blockers,
            )
            print("\n".join(plan))
        return 1 if blockers else 0

    first_video = Path(args.videos[0])
    # A preview has a work dir of its own (see preview_clip), and its log goes there too.
    stem = f"{first_video.stem}.preview{args.preview}s" if args.preview else first_video.stem
    work_dir = Path.cwd() / f"{stem}_work"
    work_dir.mkdir(exist_ok=True)
    logger = Logger(work_dir,
                    level=logging.DEBUG if args.verbose else logging.INFO,
                    json_format=(args.log_format == "json"))

    logger.info("╔════════════════════════════════════════════════════════╗")
    _title = f"Voxa v{__version__} - Configuration"[:56]
    _pad = 56 - len(_title)
    logger.info("║" + " " * (_pad // 2) + _title + " " * (_pad - _pad // 2) + "║")
    logger.info("╚════════════════════════════════════════════════════════╝")
    logger.info(f"📹 Videos: {len(args.videos)}")
    logger.info(f"🌍 Target Language: {args.target_lang}")
    logger.info(f"🎙️  TTS Engine: {args.tts}")
    if args.tts == "xtts":
        logger.info(f"🎤 Voice Sample: {args.voice_sample or 'auto-extract from video'}")
    logger.info(f"🔤 Translator: {args.translator}")
    if args.translator in LLM_PROVIDERS:
        logger.info(f"🤖 {args.translator} Model: {getattr(args, f'{args.translator}_model')}")
    logger.info(f"🧠 Whisper Model: {args.whisper_model}")
    if args.translator in LLM_PROVIDERS:
        # --parallel never reaches an LLM translator: context-aware batch translation
        # handles the whole block in one call and takes that branch first.
        logger.info("⚡ Parallel Processing: n/a (context-aware batch translation)")
    else:
        logger.info(f"⚡ Parallel Processing: {'Yes' if args.parallel else 'No'}")
    logger.info(f"🎭 Emotion Detection: {'Yes' if args.detect_emotion else 'No'}")
    logger.info(f"📈 Auto Rate Adjust: {'Yes' if args.auto_rate else 'No'}")
    logger.info(f"🎵 Audio Stretching: {'Yes' if not args.no_stretch else 'No'}")
    logger.info("")

    try:
        # Propagate the pipeline's status: a failed run (bad key, no speech, missing model)
        # must exit non-zero, or `voxa serve` reports the job as done and hands back an
        # undubbed video.
        if len(args.videos) > 1:
            return await batch_process(args.videos, args, logger)
        return await process_video(args.videos[0], args, logger)
    except KeyboardInterrupt:
        logger.info("\n⚠️  Process interrupted by user")
        return 130
    except FFmpegError as e:
        # ffmpeg already explained itself; don't bury that behind a stack trace.
        logger.error(f"❌ {e}")
        return 1
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        if args.verbose:
            import traceback
            logger.error(traceback.format_exc())
        return 1


# ─────────────────────────────────────────────
#  voxa doctor — what this install can do, and how to fix what it can't
# ─────────────────────────────────────────────

class DoctorCheck(NamedTuple):
    section: str
    name: str
    # "ok"; "warn" — works, with a caveat; "fail" — Voxa can't run; "off" — an optional part
    # that isn't set up.
    status: str
    detail: str
    fix: str = ""


DOCTOR_SECTIONS = ("Required", "Speed", "Translation", "Speech", "Extras", "Disk", "Updates")
_DOCTOR_ICONS = {"ok": "✅", "warn": "⚠️ ", "fail": "❌", "off": "➖"}


def _in_pipx() -> bool:
    return "pipx" in sys.prefix.lower()


def _uv_tool_extras() -> Optional[List[str]]:
    """The extras Voxa was installed with, when uv installed it as a tool (`uv tool install`,
    which the one-line installers use). Such an environment has no pip; uv records what it
    installed in uv-receipt.toml. None for any other kind of install."""
    try:
        receipt = (Path(sys.prefix) / "uv-receipt.toml").read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.search(r'name\s*=\s*"voxa-dub"[^}]*?extras\s*=\s*\[([^\]]*)\]', receipt)
    return re.findall(r'"([^"]+)"', match.group(1)) if match else []


def _in_container() -> bool:
    """Running in a Docker or Podman container."""
    return Path("/.dockerenv").exists() or Path("/run/.containerenv").exists()


def _setup_dir() -> Optional[Path]:
    """The folder VoxaSetup.exe installed this copy of Voxa into, or None. Setup keeps the
    tool's environment in <folder>\tools\voxa-dub, beside its uninstaller."""
    folder = Path(sys.prefix).parent.parent
    return folder if (folder / "Uninstall Voxa.exe").exists() else None


def _uv_tool_command(extras: Sequence[str], flag: str = "--upgrade") -> str:
    """uv's command that installs Voxa again as a tool, with these extras. uv replaces the
    tool's environment, so the extras it already has are named again. So is the PyTorch
    backend, as the one-line installers set it: uv doesn't keep it, and re-resolving without
    it takes PyTorch from PyPI alone, which on Linux is the CUDA build (about 3 GB)."""
    spec = f"voxa-dub[{','.join(sorted(set(extras)))}]" if extras else "voxa-dub"
    setup = _setup_dir()
    if setup is None:
        return f'uv tool install {flag} --torch-backend auto "{spec}"'
    # VoxaSetup.exe keeps its own uv, Python and Voxa in its folder and tells uv so (voxa.nsi,
    # UvEnvironment). Without the same settings, uv would install a second Voxa elsewhere. The
    # version stays this one: the next Setup upgrades it, and keeps the extras (extras.nsh).
    # PowerShell, which Windows' terminal opens.
    def quoted(path: Path) -> str:
        return "'" + str(path).replace("'", "''") + "'"
    settings = {"UV_TOOL_DIR": quoted(setup / "tools"), "UV_TOOL_BIN_DIR": quoted(setup / "bin"),
                "UV_PYTHON_INSTALL_DIR": quoted(setup / "python"),
                "UV_PYTHON_PREFERENCE": "'only-managed'", "UV_NO_CACHE": "'1'",
                "UV_NO_CONFIG": "'1'"}
    python = f"{sys.version_info.major}.{sys.version_info.minor}"
    return ("; ".join(f"$env:{name}={value}" for name, value in settings.items())
            + f"; & {quoted(setup / 'uv.exe')} tool install {flag} --torch-backend auto"
            f' --python {python} "{spec}=={__version__}"')


def _install_hint(extra: str) -> str:
    """The command that adds an extra to *this* install. uv and pipx keep Voxa in an
    environment of their own, where a plain `pip install` would land somewhere else; in a
    container, one would be gone with the container, so it belongs in the image."""
    if _in_container():
        return f'add it to the image:  RUN pip install "voxa-dub[{extra}]"'
    uv_extras = _uv_tool_extras()
    if uv_extras is not None:
        return _uv_tool_command([*uv_extras, extra])
    if _in_pipx():
        try:
            from importlib.metadata import requires
            pkgs = [r.split(";")[0].strip() for r in requires("voxa-dub") or []
                    if f'extra == "{extra}"' in r]
        except Exception:
            pkgs = []
        if pkgs:
            return "pipx inject voxa-dub " + " ".join(f'"{p}"' if "[" in p else p for p in pkgs)
    return f'"{sys.executable}" -m pip install "voxa-dub[{extra}]"'


def _reinstall_hint() -> str:
    uv_extras = _uv_tool_extras()
    if uv_extras is not None:
        return _uv_tool_command(uv_extras, "--reinstall")
    if _in_pipx():
        return "pipx reinstall voxa-dub"
    return f'"{sys.executable}" -m pip install --force-reinstall voxa-dub'


def _upgrade_hint(requirement: str) -> str:
    """The command that upgrades one dependency inside *this* install. uv re-resolves the
    tool's whole environment with --upgrade, so it is named by the tool, not the package."""
    uv_extras = _uv_tool_extras()
    if uv_extras is not None:
        return _uv_tool_command(uv_extras)
    if _in_pipx():
        return f'pipx runpip voxa-dub install --upgrade "{requirement}"'
    return f'"{sys.executable}" -m pip install --upgrade "{requirement}"'


def _ffmpeg_hint() -> str:
    """The FFMPEG_INSTALL_HINT line for this platform."""
    if sys.platform == "win32":
        return "winget install Gyan.FFmpeg"
    if sys.platform == "darwin":
        return "brew install ffmpeg"
    return "sudo apt install ffmpeg   (Fedora/RHEL: sudo dnf install ffmpeg)"


# ── Updates: is a newer Voxa out, and how does this install get it ──
PYPI_JSON_URL = "https://pypi.org/pypi/voxa-dub/json"
REPO_URL = "https://github.com/akshinmrv/Voxa"
SETUP_EXE_URL = f"{REPO_URL}/releases/latest/download/VoxaSetup.exe"
IMAGE = "ghcr.io/akshinmrv/voxa"
UPDATE_CHECK_EVERY = 24 * 3600     # seconds between two questions to PyPI
UPDATE_RETRY_AFTER = 3600          # after one that failed
_UPDATE_LOCK = threading.Lock()


def update_check_disabled() -> bool:
    """VOXA_NO_UPDATE_CHECK=1 keeps Voxa from asking PyPI about new versions at all."""
    value = os.environ.get("VOXA_NO_UPDATE_CHECK", "").strip().lower()
    return value not in ("", "0", "false", "no", "off")


def _update_cache() -> Path:
    return voxa_home() / "update.json"


def _release_number(version: Optional[str]) -> Optional[Tuple[int, int, int]]:
    """(1, 16, 0) for "1.16.0". None for anything but a plain release (a pre-release, a dev
    or local build, an unknown version): those are never offered, nor compared."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", (version or "").strip())
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def _ask_pypi(timeout: float) -> str:
    request = urllib.request.Request(PYPI_JSON_URL, headers={
        "Accept": "application/json", "User-Agent": f"voxa/{__version__}"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return str(json.load(response)["info"]["version"])


def latest_version(timeout: float = 4.0, now: Optional[float] = None) -> Optional[str]:
    """The newest Voxa on PyPI, or None when it isn't known. PyPI is asked at most once a day
    (an hour after an attempt that failed) and the answer is kept in ~/.voxa/update.json. The
    request is a plain GET of PyPI's public JSON for voxa-dub: nothing about the machine,
    its user or their videos goes with it, only a User-Agent naming this version."""
    now = time.time() if now is None else now
    cache = _update_cache()
    with _UPDATE_LOCK:
        try:
            kept = json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kept = {}
        kept = kept if isinstance(kept, dict) else {}
        latest = kept.get("latest") if isinstance(kept.get("latest"), str) else None
        checked = kept.get("checked")
        wait = UPDATE_RETRY_AFTER if kept.get("failed") else UPDATE_CHECK_EVERY
        if isinstance(checked, (int, float)) and 0 <= now - checked < wait:
            return latest
        try:
            latest, failed = _ask_pypi(timeout), False
        except Exception:
            failed = True       # offline, or PyPI didn't answer: the last answer stands
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache.with_name(f"{cache.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps({"checked": now, "latest": latest, "failed": failed}),
                           encoding="utf-8")
            tmp.replace(cache)
        except OSError:
            pass
        return latest


def _install_kind() -> str:
    """How this copy of Voxa was installed: "container", "setup" (VoxaSetup.exe), "source"
    (a git checkout), "uv" (uv tool: the one-line installers), "pipx" or "pip"."""
    if _in_container():
        return "container"
    if _setup_dir() is not None:
        return "setup"
    if (Path(__file__).resolve().parent / ".git").exists():
        return "source"
    if _uv_tool_extras() is not None:
        return "uv"
    return "pipx" if _in_pipx() else "pip"


def update_hint(kind: Optional[str] = None) -> Dict[str, Optional[str]]:
    """How this install gets the newest Voxa: a command to run, or a file to download."""
    kind = kind or _install_kind()
    command: Optional[str] = None
    download: Optional[str] = None
    if kind == "container":
        command = f"docker pull {IMAGE}:latest"
    elif kind == "setup":
        download = SETUP_EXE_URL      # it upgrades the install it finds, keeping ~/Voxa
    elif kind == "source":
        command = f'git -C "{Path(__file__).resolve().parent}" pull'
    elif kind == "uv":
        command = _uv_tool_command(_uv_tool_extras() or [])
    elif kind == "pipx":
        command = "pipx upgrade voxa-dub"
    else:
        command = f'"{sys.executable}" -m pip install --upgrade voxa-dub'
    return {"kind": kind, "command": command, "download": download}


def update_status(enabled: bool = True) -> dict:
    """What the console and `voxa doctor` say about updates: this version, PyPI's newest,
    whether that is newer, and if so how to get it and where its release notes are."""
    status: dict = {"current": __version__, "latest": None, "newer": False,
                    "disabled": False, "kind": None, "command": None, "download": None,
                    "notes": None}
    if not enabled or update_check_disabled():
        status["disabled"] = True
        return status
    latest = latest_version()
    status["latest"] = latest
    mine, theirs = _release_number(__version__), _release_number(latest)
    if mine and theirs and theirs > mine:
        status.update(update_hint(), newer=True, notes=f"{REPO_URL}/releases/tag/v{latest}")
    return status


def _tool_version(cmd: str) -> str:
    """The version `cmd -version` reports (ffmpeg's style), or "installed" if it can't say."""
    try:
        out = subprocess.run([cmd, "-version"], capture_output=True, text=True,
                             timeout=10).stdout
        match = re.search(r"version (\S+)", out)
        return match.group(1) if match else "installed"
    except Exception:
        return "installed"


def _ollama_models(timeout: float = 2.0) -> Optional[List[str]]:
    """The models the Ollama server has, or None when it isn't running."""
    try:
        with urllib.request.urlopen(_ollama_url("/api/tags"), timeout=timeout) as r:
            return [m.get("name", "") for m in json.loads(r.read()).get("models", [])]
    except Exception:
        return None


def _has_module(name: str) -> bool:
    """Whether `name` is installed, without importing it (some of these take seconds)."""
    import importlib.util
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _online_checks() -> List[DoctorCheck]:
    """The network services the free engines rely on, tried once each (--online)."""
    checks = []
    try:
        out = GoogleTranslator(source="en", target="az").translate("Good morning")
        if out and out.strip().lower() != "good morning":
            checks.append(DoctorCheck("Translation", "Google (online)", "ok", "reachable"))
        else:
            checks.append(DoctorCheck("Translation", "Google (online)", "warn",
                                      "answered without translating"))
    except Exception as e:
        checks.append(DoctorCheck(
            "Translation", "Google (online)", "warn", f"failed: {str(e)[:90]}",
            "Google's free endpoint limits each IP; use another --translator "
            "(Ollama locally, or an API) or set --fallback-translator"))
    try:
        voices = asyncio.run(edge_tts.list_voices())
        checks.append(DoctorCheck("Speech", "Edge (online)", "ok", f"{len(voices)} voices"))
    except Exception as e:
        checks.append(DoctorCheck("Speech", "Edge (online)", "warn", f"failed: {str(e)[:90]}",
                                  "Edge needs Microsoft's service; Piper works offline"))
    try:
        req = urllib.request.Request("https://huggingface.co", method="HEAD")
        urllib.request.urlopen(req, timeout=10)
        checks.append(DoctorCheck("Extras", "Hugging Face", "ok",
                                  "reachable (Piper voices and models download from it)"))
    except Exception as e:
        checks.append(DoctorCheck("Extras", "Hugging Face", "warn", f"failed: {str(e)[:90]}",
                                  "model and voice downloads will fail until it is reachable"))
    return checks


def _imports_cleanly(module: str) -> Optional[str]:
    """None if `module` imports, else the error's type. Its own warnings are kept quiet."""
    import importlib
    import warnings
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            importlib.import_module(module)
        return None
    except Exception as e:
        return type(e).__name__


_PROVIDER_NAMES = {"openai": "OpenAI", "anthropic": "Anthropic", "openrouter": "OpenRouter",
                   "deftrouter": "Deftrouter"}


def doctor_checks(online: bool = False, deep: bool = False) -> List[DoctorCheck]:
    """Everything `voxa doctor` reports, in DOCTOR_SECTIONS order. Never shows a key's value,
    only whether it is set. With deep, the extras known to break on a dependency update
    (XTTS, pyannote) are imported, not just found, which takes a while."""
    checks: List[DoctorCheck] = []

    def add(*args, **kwargs):
        checks.append(DoctorCheck(*args, **kwargs))

    # ── Required: without these nothing runs ──
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        add("Required", "FFmpeg", "ok", f"{_tool_version(ffmpeg)}  ({ffmpeg})")
    else:
        add("Required", "FFmpeg", "fail", "not found on PATH", _ffmpeg_hint())
    if _MISSING_DEPS:
        add("Required", "Python packages", "fail", "missing: " + ", ".join(_MISSING_DEPS),
            _reinstall_hint())
    else:
        add("Required", "Python packages", "ok", "all installed")

    # ── Speed ──
    if torch is not None and torch.cuda.is_available():
        add("Speed", "GPU", "ok", f"{torch.cuda.get_device_name(0)} (CUDA)")
    elif shutil.which("nvidia-smi"):
        add("Speed", "GPU", "warn", "an NVIDIA GPU is present, but this torch can't use it",
            "install the CUDA build of torch: "
            f"{REPO_URL}/blob/main/docs/INSTALL.md#gpu")
    elif sys.platform == "darwin" and mps_usable():
        add("Speed", "GPU", "warn", "Apple's GPU (MPS) is here, unused by default: the local "
            "models run on the CPU", "try it with --device mps (experimental)")
    else:
        add("Speed", "GPU", "warn", "none — Whisper and the local voices run on the CPU, slower")
    add("Speed", "Threads", "ok", doctor_threads(cpu_limits(), os.environ.get("OMP_NUM_THREADS")))
    cuda = torch is not None and torch.cuda.is_available()
    if _has_module("faster_whisper"):
        add("Speed", "faster-whisper", "ok",
            "installed: the console transcribes with it on this GPU (--whisper-backend auto)"
            if cuda else "installed (--whisper-backend faster)")
    else:
        add("Speed", "faster-whisper", "off",
            "the console would transcribe with it on this GPU, quicker than openai-whisper"
            if cuda else "2-4× quicker transcription", _install_hint("faster"))

    # ── Translation ──
    add("Translation", "Google", "ok", "free, no key; needs the internet")
    models = _ollama_models()
    where = "" if not os.environ.get("OLLAMA_HOST") else f" at {_ollama_url('')}"
    if models is None:
        add("Translation", "Ollama", "off", f"not running{where} (local, offline translation)",
            "install it from ollama.com, then: ollama pull llama3")
    elif models:
        add("Translation", "Ollama", "ok", "running — " + ", ".join(models[:4]))
    else:
        add("Translation", "Ollama", "warn", "running, but has no models",
            "ollama pull llama3")
    for pid in sorted(LLM_PROVIDERS):
        env_key = LLM_PROVIDERS[pid]["env_key"]
        name = _PROVIDER_NAMES.get(pid, pid.capitalize())
        if pid == "anthropic" and not _has_module("anthropic"):
            add("Translation", name, "off", "package not installed", _install_hint("anthropic"))
        elif os.environ.get(env_key):
            add("Translation", name, "ok", f"{env_key} is set")
        else:
            add("Translation", name, "off", f"{env_key} isn't set",
                f"pass it to the container:  docker run -e {env_key}=..." if _in_container()
                else f"set {env_key}, or add the key in the console's Settings")

    # ── Speech ──
    if edge_tts is not None:
        add("Speech", "Edge", "ok", "free, no key; needs the internet")
    else:
        add("Speech", "Edge", "fail", _edge_trouble(), _reinstall_hint())
    server = os.environ.get("OPENAI_TTS_BASE_URL")
    if server:
        sent = ("OPENAI_TTS_API_KEY is sent to it" if os.environ.get("OPENAI_TTS_API_KEY")
                else "no key is sent to it")
        add("Speech", "OpenAI", "ok", f"self-hosted server: {server}; {sent}")
    elif os.environ.get("OPENAI_API_KEY"):
        add("Speech", "OpenAI", "ok", "OPENAI_API_KEY is set")
    else:
        add("Speech", "OpenAI", "off", "OPENAI_API_KEY isn't set",
            "set OPENAI_API_KEY, or point --openai-tts-base-url at a self-hosted server")
    if gemini_api_key():
        named = "GEMINI_API_KEY" if os.environ.get("GEMINI_API_KEY") else "GOOGLE_API_KEY"
        add("Speech", "Gemini", "ok", f"{named} is set")
    else:
        add("Speech", "Gemini", "off", "GEMINI_API_KEY isn't set",
            "pass it to the container:  docker run -e GEMINI_API_KEY=..." if _in_container()
            else "make a key at aistudio.google.com/apikey and set GEMINI_API_KEY")
    piper = _find_piper()
    if piper:
        add("Speech", "Piper", "ok", f"offline; voices download on first use  ({piper})")
    else:
        add("Speech", "Piper", "off", "offline speech, not installed", _install_hint("piper"))
    if not _has_module("TTS"):
        add("Speech", "XTTS", "off", "voice cloning, not installed (weights are non-commercial)",
            _install_hint("xtts"))
    elif not deep:
        add("Speech", "XTTS", "ok", "installed (non-commercial weights); --deep checks it loads")
    elif (error := _imports_cleanly("TTS.api")) is None:
        add("Speech", "XTTS", "ok", "loads (weights are non-commercial, see NOTICE.md)")
    else:
        add("Speech", "XTTS", "warn", f"installed, but it won't import ({error})",
            'pin a transformers it works with: pip install "transformers==4.53.0"')
    import voxa_engines
    for engine in voxa_engines.catalogue():
        name = engine["label"].split()[0]
        section = "Speech" if engine["kind"] == "tts" else "Extras"
        if engine["installed"] and engine.get("runsOn") == "gpu" and engine.get("gpu"):
            newer = (f" with PyTorch {engine['torchOverride']}, newer than it pins"
                     if engine.get("torchOverride") else "")
            add(section, name, "ok",
                f"installed, computes on {engine['gpu']}{newer} ({engine['path']})")
        elif engine["installed"] and engine.get("runsOn") == "cpu" and engine.get("gpu"):
            add(section, name, "warn",
                f"installed, but on the CPU: no PyTorch it takes runs on {engine['gpu']} "
                f"({engine['path']})", f"voxa engines install {engine['id']}   (after a driver "
                f"update, to try the GPU again)")
        elif engine["installed"]:
            add(section, name, "ok", f"installed ({engine['path']})")
        else:
            add(section, name, "off", f"{engine['description'][0].lower()}"
                f"{engine['description'][1:].rstrip('.')}; not installed",
                f"voxa engines install {engine['id']}   (about {engine['download_gb']:g} GB)")

    # ── Extras ──
    if _ytdlp_available():
        add("Extras", "URL input", "ok", "yt-dlp installed")
    else:
        add("Extras", "URL input", "off", "a file's own link (direct, Drive, S3) works; "
            "links to sites like YouTube need yt-dlp", _install_hint("url"))
    token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN")
    if not _has_module("pyannote"):
        add("Extras", "Diarization", "off", "a voice per speaker (--diarize)",
            _install_hint("diarize"))
    elif deep and (error := _imports_cleanly("pyannote.audio")) is not None:
        add("Extras", "Diarization", "warn", f"installed, but it won't import ({error})",
            _install_hint("diarize"))
    elif token:
        add("Extras", "Diarization", "ok", "installed, HF_TOKEN is set")
    else:
        add("Extras", "Diarization", "warn", "installed, but HF_TOKEN isn't set",
            "accept the terms at hf.co/pyannote/speaker-diarization-3.1, then set HF_TOKEN")
    if not all(_has_module(m) for m in ("fastapi", "uvicorn")):
        add("Extras", "Console", "off", "the browser console (voxa studio)",
            _install_hint("serve"))
    else:
        try:
            from voxa_ui import static_dir
            bundled = static_dir() is not None
        except ImportError:
            bundled = False
        if bundled and _in_container():
            add("Extras", "Console", "ok", "run: docker run -p 127.0.0.1:8000:8000 … "
                "serve --host 0.0.0.0, then open http://127.0.0.1:8000")
        elif bundled and _has_module("webview"):
            add("Extras", "Console", "ok", "run: voxa studio (it opens in a window of its own)")
        elif bundled and sys.platform in ("win32", "darwin"):
            add("Extras", "Console", "ok", "run: voxa studio (it opens in the browser)",
                f"for a window of its own: {_install_hint('studio')}")
        elif bundled:
            add("Extras", "Console", "ok", "run: voxa studio (it opens in the browser)")
        else:
            add("Extras", "Console", "warn", "server installed, but this install has no console",
                "in a source checkout: cd web && npm run build:console")

    # ── Disk ──
    try:
        free_gb = shutil.disk_usage(Path.home()).free / 1024 ** 3
        if free_gb >= 10:
            add("Disk", "Free space", "ok", f"{free_gb:.0f} GB")
        else:
            add("Disk", "Free space", "warn", f"{free_gb:.1f} GB",
                "local models take several GB each; free some space before downloading them")
    except OSError:
        pass

    # ── Updates ──
    status = update_status()
    if status["disabled"]:
        add("Updates", "Voxa", "off", "not checked (VOXA_NO_UPDATE_CHECK is set)")
    elif status["newer"]:
        add("Updates", "Voxa", "warn", f"{status['latest']} is out; this is {__version__}",
            status["command"] or f"download and run {status['download']}")
    elif status["latest"] == __version__:
        add("Updates", "Voxa", "ok", f"{__version__}, the newest")
    elif status["latest"]:
        add("Updates", "Voxa", "ok", f"{__version__} (PyPI's newest is {status['latest']})")
    else:
        add("Updates", "Voxa", "off", "couldn't ask PyPI for the newest version")

    if online:
        checks.extend(_online_checks())
    order = {s: i for i, s in enumerate(DOCTOR_SECTIONS)}
    return sorted(checks, key=lambda c: order.get(c.section, len(order)))


def print_doctor(checks: Sequence[DoctorCheck]) -> None:
    import platform
    print(f"Voxa {__version__} · Python {platform.python_version()} · "
          f"{platform.system()} {platform.release()}")
    for section in DOCTOR_SECTIONS:
        rows = [c for c in checks if c.section == section]
        if not rows:
            continue
        print(f"\n{section}")
        for c in rows:
            print(f"  {_DOCTOR_ICONS.get(c.status, '?')} {c.name:<17}{c.detail}")
            if c.fix and c.status != "ok":
                print(f"       → {c.fix}")
    print()
    if any(c.status == "fail" for c in checks):
        print("❌ Voxa can't dub until the ❌ items above are fixed.")
    else:
        print("✅ Ready to dub. ➖ items are optional extras.")


def doctor_cli(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="voxa doctor",
        description="Check what this install can do, and how to fix what it can't.")
    parser.add_argument("--online", action="store_true",
                        help="Also try the network services the free engines use "
                             "(Google, Microsoft Edge, Hugging Face)")
    parser.add_argument("--deep", action="store_true",
                        help="Import the extras that break on dependency updates (XTTS, "
                             "pyannote) instead of only finding them; slower")
    parser.add_argument("--json", action="store_true", help="Print the checks as JSON")
    parser.add_argument("--env-file", default=default_env_file(),
                        help="Read API keys from this .env file, as a run would (default: .env, "
                             "or the one in VOXA_HOME)")
    args = parser.parse_args(argv)
    load_dotenv(args.env_file)
    # The icons must survive a legacy console codepage (e.g. cp1254) and a redirect.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    checks = doctor_checks(online=args.online, deep=args.deep)
    code = 1 if any(c.status == "fail" for c in checks) else 0
    try:
        if args.json:
            print(json.dumps([c._asdict() for c in checks], ensure_ascii=False, indent=2))
        else:
            print_doctor(checks)
        sys.stdout.flush()
    except BrokenPipeError:
        # The reader went away (`voxa doctor | head`): stop quietly, and point stdout at
        # nothing so Python's own flush at exit doesn't raise again (audit F-12).
        _silence_stdout()
    return code


def _silence_stdout() -> None:
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
    except (AttributeError, OSError, ValueError):
        pass


_COMMERCIAL_NOTE = {"yes": "commercial use allowed",
                    "credit": "commercial use allowed if you credit it",
                    "no": "not for commercial use", "unknown": "licence unclear"}


def voices_cli(argv: Sequence[str]) -> int:
    """`voxa voices --lang az`: the voices to choose from for a language."""
    parser = argparse.ArgumentParser(
        prog="voxa voices",
        description="The voices to choose from for a language: Edge's (--edge-voice, "
                    "--speaker-voices), Piper's (--speaker-voices) and Gemini's "
                    "(--gemini-voice, --speaker-voices).")
    parser.add_argument("--lang", required=True, help="Target language, e.g. az or en")
    parser.add_argument("--engine", choices=["edge", "piper", "gemini"], action="append",
                        help="Only this engine's (default: all three)")
    parser.add_argument("--json", action="store_true", help="Print them as JSON")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    found, failed = {}, False
    for engine in args.engine or ["edge", "piper", "gemini"]:
        try:
            found[engine] = asyncio.run(voice_catalogue(engine, args.lang))
        except Exception as e:
            print(f"❌ Couldn't list {engine}'s voices: {e}", file=sys.stderr)
            failed = True
    if args.json:
        print(json.dumps(found, ensure_ascii=False, indent=2))
        return 1 if failed else 0
    for engine, voices in found.items():
        print(f"{engine.capitalize()} ({args.lang}): " + ("" if voices else "none"))
        for v in voices:
            notes = [v.get("gender") or "", v.get("style") or "",
                     "styles" if v.get("styles") else "",
                     "" if v.get("installed", True) else "downloads on first use"]
            print(f"  {v['id']:<34}{', '.join(n for n in notes if n)}")
    return 1 if failed else 0


def find_work_dirs(root: Path, older_than_days: float = 0,
                   now: Optional[float] = None) -> List[Tuple[Path, int, float]]:
    """The work dirs Voxa left under `root` (each `<video>_work` with Voxa's state.json in it,
    in `root` and the folders right under it), last touched more than older_than_days days
    ago: each with its size in bytes and its age in days, oldest first."""
    now = time.time() if now is None else now
    found = []
    for path in sorted({*root.glob("*_work"), *root.glob("*/*_work")}):
        state = path / "state.json"
        try:
            if not path.is_dir() or not state.is_file():
                continue
            json.loads(state.read_text(encoding="utf-8")).get("steps_completed")
            age = (now - state.stat().st_mtime) / 86400
        except (OSError, ValueError, AttributeError):
            continue
        if age < older_than_days:
            continue
        size = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
        found.append((path, size, age))
    return sorted(found, key=lambda item: -item[2])


def _gb(size: int) -> str:
    return f"{size / (1 << 30):.2f} GB" if size >= 1 << 28 else f"{size / (1 << 20):.0f} MB"


def clean_cli(argv: Sequence[str]) -> int:
    """`voxa clean`: the work dirs dubs left, and with --yes, deleting them."""
    parser = argparse.ArgumentParser(
        prog="voxa clean",
        description="List the work dirs Voxa's dubs left (<video>_work, with the audio, "
                    "transcript and clips a dub is resumed from), and with --yes delete them. "
                    "The dubbed videos next to them stay.")
    parser.add_argument("folder", nargs="?", default=".",
                        help="Where to look: this folder and the folders in it (default: .)")
    parser.add_argument("--older-than", type=float, default=0, metavar="DAYS",
                        help="Only work dirs untouched for this many days")
    parser.add_argument("--yes", action="store_true", help="Delete them (default: only list)")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    found = find_work_dirs(Path(args.folder), args.older_than)
    if not found:
        print("Nothing to clean: no Voxa work dirs here"
              + (f" older than {args.older_than:g} days." if args.older_than else "."))
        return 0
    for path, size, age in found:
        print(f"  {_gb(size):>10}  {age:5.0f} days  {path}")
    total = sum(size for _, size, _ in found)
    if not args.yes:
        print(f"{len(found)} work dir(s), {_gb(total)}. Run again with --yes to delete them; "
              f"a dub of those videos would then start over.")
        return 0
    for path, _, _ in found:
        shutil.rmtree(path, ignore_errors=True)
    print(f"🧹 Deleted {len(found)} work dir(s), {_gb(total)}.")
    return 0


def engines_cli(argv: Sequence[str]) -> int:
    """`voxa engines`: the engines Voxa installs into environments of their own."""
    import voxa_engines
    parser = argparse.ArgumentParser(
        prog="voxa engines",
        description="List, install and remove the engines Voxa keeps in environments of "
                    f"their own ({voxa_engines.engines_dir()}).")
    sub = parser.add_subparsers(dest="action")
    listing = sub.add_parser("list", help="What can be installed, and what is (the default)")
    listing.add_argument("--json", action="store_true", help="Print the catalogue as JSON")
    sub.add_parser("install", help="Install an engine").add_argument("engine")
    sub.add_parser("remove", help="Remove an installed engine").add_argument("engine")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass

    try:
        if args.action == "install":
            engine = voxa_engines.get(args.engine)
            print(f"Installing {engine.label} ({engine.licence}, "
                  f"{_COMMERCIAL_NOTE.get(engine.commercial, engine.commercial)}). "
                  f"It downloads about {engine.download_gb:g} GB, partly on first use.")
            if engine.notice:
                print(f"ℹ️  {engine.notice}")
            voxa_engines.install(engine.id)
            use = {"tts": f"--tts {engine.id}", "asr": f"--whisper-backend {engine.id}",
                   }.get(engine.kind, "--separate")
            print(f"✅ Ready: voxa video.mp4 {use} --target_lang tr")
            return 0
        if args.action == "remove":
            voxa_engines.remove(args.engine)
            print(f"Removed {voxa_engines.get(args.engine).label}.")
            return 0
    except voxa_engines.EngineError as e:
        print(f"❌ {e}")
        return 1

    engines = voxa_engines.catalogue()
    if getattr(args, "json", False):
        print(json.dumps(engines, ensure_ascii=False, indent=2))
        return 0
    print(f"Engines Voxa installs separately ({voxa_engines.engines_dir()})\n")
    for e in engines:
        icon = "✅" if e["installed"] else "➖"
        languages = f"{len(e['languages'])} languages" if e["languages"] else "any language"
        print(f"  {icon} {e['id']:<12} {e['label']} — {e['description']}")
        print(f"     {'':<12} {e['licence']}, "
              f"{_COMMERCIAL_NOTE.get(e['commercial'], e['commercial'])}; {languages}")
        if not e["installed"]:
            print(f"     {'':<12} → voxa engines install {e['id']}   "
                  f"(about {e['download_gb']:g} GB)")
    return 0


# ── `voxa cloud setup`: a GPU server in one command (audit F-10) ──

def default_cloud_home() -> Path:
    """VOXA_HOME, else /workspace/voxa where there is a /workspace (a RunPod network volume,
    which outlives the pod), else ~/voxa."""
    home = os.environ.get("VOXA_HOME", "").strip()
    if home:
        return Path(home).expanduser()
    return Path("/workspace/voxa") if Path("/workspace").is_dir() else Path.home() / "voxa"


def serve_script(home: Path, host: str, port: int, voxa_cmd: str) -> str:
    """The script that keeps `voxa serve` running for `voxa cloud setup`: it starts it again
    when it stops, and says how full the disk is each time. Pure."""
    return (
        "#!/bin/sh\n"
        "# Made by `voxa cloud setup`: keeps `voxa serve` running, starting it again whenever\n"
        "# it stops. Run it in the background:  nohup ./voxa-serve.sh >> serve.log 2>&1 &\n"
        f"export VOXA_HOME='{home.as_posix()}'\n"
        'cd "$VOXA_HOME" || exit 1\n'
        "while true; do\n"
        '  df -h "$VOXA_HOME" | awk \'NR==2 {print "disk: " $4 " free of " $2}\'\n'
        f"  {voxa_cmd} serve --host {host} --port {port}\n"
        '  echo "voxa serve stopped (exit $?); starting it again in 5 s"\n'
        "  sleep 5\n"
        "done\n")


def cloud_cli(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="voxa cloud", description="Set Voxa up on a GPU server (a cloud pod).")
    sub = parser.add_subparsers(dest="command", required=True)
    setup = sub.add_parser(
        "setup", help="one folder for everything, the keys, and `voxa serve` kept running")
    setup.add_argument("--home", default=None,
                       help="where Voxa keeps everything (VOXA_HOME; default: /workspace/voxa "
                            "on a pod with a /workspace volume, else ~/voxa)")
    setup.add_argument("--host", default="0.0.0.0",
                       help="what `voxa serve` listens on (default: 0.0.0.0, reachable from "
                            "outside; it then asks for an access token)")
    setup.add_argument("--port", type=int, default=8000)
    setup.add_argument("--env-file", default=".env",
                       help="the .env to take API keys from, if the home has none yet")
    args = parser.parse_args(argv)

    missing = [name for name in ("fastapi", "uvicorn") if not _has_module(name)]
    if missing:
        print(f"❌ `voxa serve` needs {', '.join(missing)}, which this install doesn't have, "
              f"and a script restarting it would only fail again.\n   {_install_hint('serve')}")
        return 1
    home = Path(args.home).expanduser() if args.home else default_cloud_home()
    home.mkdir(parents=True, exist_ok=True)
    print(f"📁 Everything goes in {home} (VOXA_HOME): serve/, .env, engines/, cache/")
    env = home / ".env"
    source = Path(args.env_file)
    if not env.exists() and source.is_file() and source.resolve() != env.resolve():
        shutil.copyfile(source, env)
        print(f"🔑 Copied the keys in {source} to {env}")
    # A token of its own, kept in .env: `voxa serve` makes a new one each start otherwise, and
    # after the script restarted it the console would ask for a token nobody has seen.
    lines = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
    if not any(line.strip().startswith("VOXA_TOKEN=") for line in lines):
        import secrets
        lines.append(f"VOXA_TOKEN={secrets.token_urlsafe(24)}")
        env.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"🔐 The console's access token is VOXA_TOKEN in {env}; it stays the same "
              f"when `voxa serve` starts again")
    if env.exists():
        if os.name == "posix":
            os.chmod(env, 0o600)
        names = [line.split("=", 1)[0].strip() for line in
                 env.read_text(encoding="utf-8", errors="replace").splitlines()
                 if "=" in line and not line.lstrip().startswith("#")]
        print(f"🔑 {env}: {', '.join(names) or 'no keys'} (only you can read it)")
    else:
        print(f"🔑 No .env yet: put your API keys in {env}")
    script = home / "voxa-serve.sh"
    found = shutil.which("voxa")
    command = f"'{found}'" if found else f"'{sys.executable}' -m voxa"
    script.write_text(serve_script(home, args.host, args.port, command),
                      encoding="utf-8", newline="\n")
    if os.name == "posix":
        os.chmod(script, 0o755)
    print(f"🧵 Threads: {doctor_threads(cpu_limits())}")
    if torch is not None and torch.cuda.is_available():
        print(f"🎮 GPU: {torch.cuda.get_device_name(0)}")
    else:
        print("🎮 No CUDA GPU: Whisper and the local voices would run on the CPU")
    usage = shutil.disk_usage(home)
    print(f"💽 {usage.free / (1 << 30):.0f} GB free of {usage.total / (1 << 30):.0f} GB; the "
          f"console holds a dub while less than 5 GB is free")
    print(f"\nStart it, kept running:\n  nohup {script} >> {home / 'serve.log'} 2>&1 &\n"
          f"and to use the same folder from `voxa` on this machine:\n"
          f"  export VOXA_HOME={home}")
    return 0


def cli():
    """Synchronous console-script entry point (see pyproject [project.scripts])."""
    apply_voxa_home()
    # `voxa doctor` checks the install and says how to fix what's missing.
    if sys.argv[1:2] == ["doctor"]:
        sys.exit(doctor_cli(sys.argv[2:]))
    # `voxa engines` installs and removes the engines that live in environments of their own.
    if sys.argv[1:2] == ["engines"]:
        sys.exit(engines_cli(sys.argv[2:]))
    # `voxa cloud setup` makes a GPU server ready in one command.
    if sys.argv[1:2] == ["cloud"]:
        sys.exit(cloud_cli(sys.argv[2:]))
    # `voxa voices --lang az` lists the voices to choose from.
    if sys.argv[1:2] == ["voices"]:
        sys.exit(voices_cli(sys.argv[2:]))
    # `voxa clean` lists (and with --yes deletes) the work dirs dubs left.
    if sys.argv[1:2] == ["clean"]:
        sys.exit(clean_cli(sys.argv[2:]))
    # `voxa serve` launches the optional operator web server (see voxa_server.py), and
    # `voxa studio` runs it and shows its console in a window of its own (voxa_studio.py),
    # or the browser. Both live behind the [serve] extra so the default install stays lean.
    if sys.argv[1:2] in (["serve"], ["studio"]):
        command = sys.argv[1]
        try:
            from voxa_server import run_from_cli
        except ImportError:
            print(f"❌ `voxa {command}` needs extra dependencies.\n"
                  "   Install them with:  pip install \"voxa-dub[serve]\"")
            sys.exit(1)
        if command == "studio":
            from voxa_studio import run as run_studio
            sys.exit(run_studio(sys.argv[2:]))
        sys.exit(run_from_cli(sys.argv[2:], prog="voxa serve"))
    sys.exit(asyncio.run(main()))


if __name__ == "__main__":
    cli()
