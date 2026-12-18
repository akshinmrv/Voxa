"""Make the benchmark's test videos from benchmarks/script_en.txt: one English narrator, slides
drawn here, nothing filmed or borrowed, so the files can be shared and the runs repeated.

It writes, into --out (default benchmarks/media/):

    talk-03m.mp4, talk-10m.mp4    the script's opening ~3 and ~10 minutes
    talk-30m.mp4                  all of it
    talk-<n>m.lines.json          when each line is said, and what (the reference text)

and records every file's sha256, length and lines in benchmarks/manifest.json. The narration
is Microsoft Edge's en-US-AndrewNeural through edge-tts (no key needed); each line is kept in
<out>/.lines/ so a second run only renders.

Usage::

    python benchmarks/make_media.py
    python benchmarks/make_media.py --lengths 3        # only the short one

Needs ffmpeg, Pillow, numpy, soundfile and edge-tts.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

# numpy, soundfile and Pillow are imported where they are used, so the pure parts (and their
# tests) need none of them.

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEMO = ROOT / "scripts" / "make_demo.py"
VOICE = "en-US-AndrewNeural"
LENGTHS_MIN = (3, 10, 30)


def _demo():
    """scripts/make_demo.py, for its Edge narrator, decoder, fonts and colours."""
    spec = importlib.util.spec_from_file_location("make_demo", DEMO)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def parse_script(text: str) -> list[dict]:
    """The script's lines, each with the slide it is said under. A line starting with
    "# Title | subtitle" starts a slide; every other non-empty line is said. Pure."""
    lines, title, sub = [], "", ""
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        if raw.startswith("#"):
            head, _, tail = raw.lstrip("#").partition("|")
            title, sub = head.strip(), tail.strip()
            continue
        lines.append({"text": raw, "title": title, "sub": sub})
    return lines


def lay_out(durations: list[float], lead: float, gap: float) -> list[tuple[float, float]]:
    """Each line's (start, end) when they are said one after another, `gap` seconds apart,
    the first `lead` seconds in. Pure."""
    spans, at = [], lead
    for d in durations:
        spans.append((round(at, 3), round(at + d, 3)))
        at += d + gap
    return spans


def take_until(spans: list[tuple[float, float]], seconds: float) -> int:
    """How many lines, from the first, make a clip at least `seconds` long (all of them if
    the script is shorter). Pure."""
    for n, (_, end) in enumerate(spans, 1):
        if end >= seconds:
            return n
    return len(spans)


def slide(demo, title: str, sub: str, size: tuple[int, int]):
    from PIL import Image, ImageDraw
    width, height = size
    img = Image.new("RGB", size, demo.BACKGROUND)
    draw = ImageDraw.Draw(img)
    for k, h in enumerate((10, 22, 34, 22, 10)):
        x = 56 + k * 9
        draw.rounded_rectangle((x, 60 - h // 2, x + 5, 60 + h // 2), 2, fill=demo.ACCENT)
    draw.text((112, 60), "Voxa", font=demo.font(30, bold=True), fill=demo.TEXT, anchor="lm")
    draw.text((width - 56, 60), "benchmark", font=demo.font(22), fill=demo.MUTED, anchor="rm")
    draw.text((width // 2, height // 2 - 30), title, font=demo.font(56, bold=True),
              fill=demo.TEXT, anchor="mm")
    draw.text((width // 2, height // 2 + 40), sub, font=demo.font(28), fill=demo.MUTED,
              anchor="mm")
    return img


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def render(demo, lines: list[dict], spans, track, out: Path, work: Path) -> float:
    """One slide per part of the script, shown from the part's first line to the next part's,
    over `track`. Returns the clip's length in seconds."""
    import soundfile as sf
    rate = demo.RATE
    duration = len(track) / rate
    wav = work / f"{out.stem}.wav"
    sf.write(wav, track, rate)
    parts: list[tuple[str, str, float]] = []        # (title, sub, starts at)
    for line, (start, _) in zip(lines, spans):
        if not parts or (line["title"], line["sub"]) != parts[-1][:2]:
            parts.append((line["title"], line["sub"], 0.0 if not parts else start - 0.25))
    listing = []
    for k, (title, sub, start) in enumerate(parts):
        png = work / f"{out.stem}_slide_{k}.png"
        slide(demo, title, sub, (demo.WIDTH, demo.HEIGHT)).save(png)
        end = parts[k + 1][2] if k + 1 < len(parts) else duration
        listing += [f"file '{png.as_posix()}'", f"duration {max(0.04, end - start):.3f}"]
    listing.append(f"file '{(work / f'{out.stem}_slide_{len(parts) - 1}.png').as_posix()}'")
    concat = work / f"{out.stem}_slides.txt"
    concat.write_text("\n".join(listing) + "\n", encoding="utf-8")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(concat),
         "-i", str(wav), "-r", str(demo.FPS), "-c:v", "libx264", "-preset", "veryfast",
         "-tune", "stillimage", "-crf", "28", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-b:a", "128k", "-t", f"{duration:.3f}", "-movflags", "+faststart", str(out)],
        check=True)
    return duration


def narrate(demo, text: str, mp3: Path, rounds: int = 6) -> None:
    """One line by Edge. After a few hundred requests in a row Edge stops answering for a
    while; make_demo.speak asks again within seconds, and this waits longer between rounds."""
    for attempt in range(rounds):
        try:
            asyncio.run(demo.speak(text, VOICE, mp3))
            return
        except Exception as e:                     # edge_tts.exceptions.NoAudioReceived and kin
            if attempt == rounds - 1:
                raise
            wait = 30 * (attempt + 1)
            print(f"\nEdge didn't answer ({type(e).__name__}); trying again in {wait} s")
            time.sleep(wait)


def probe_video_seconds(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(HERE / "media"), help="where the videos go")
    ap.add_argument("--lengths", type=int, nargs="+", default=list(LENGTHS_MIN),
                    help="clip lengths in minutes (default: 3 10 30)")
    ap.add_argument("--manifest", default=str(HERE / "manifest.json"))
    args = ap.parse_args()

    import numpy as np
    demo = _demo()
    lines = parse_script((HERE / "script_en.txt").read_text(encoding="utf-8"))
    out = Path(args.out)
    cache = out / ".lines"
    cache.mkdir(parents=True, exist_ok=True)

    clips = []
    for i, line in enumerate(lines):
        mp3 = cache / f"line_{i:03d}.mp3"
        stamp = mp3.with_suffix(".txt")
        if not (mp3.exists() and stamp.exists() and stamp.read_text("utf-8") == line["text"]):
            narrate(demo, line["text"], mp3)
            stamp.write_text(line["text"], encoding="utf-8")
        clips.append(demo.decode(mp3))
        print(f"\rnarrated {i + 1}/{len(lines)}", end="", flush=True)
    print()
    rate = demo.RATE
    spans = lay_out([len(c) / rate for c in clips], demo.LEAD_S, demo.GAP_S)

    manifest_path = Path(args.manifest)
    manifest = (json.loads(manifest_path.read_text(encoding="utf-8"))
                if manifest_path.exists() else {})
    videos = {v["id"]: v for v in manifest.get("videos", [])}
    for minutes in sorted(args.lengths):
        n = take_until(spans, minutes * 60)     # all of it when the script is shorter
        total = spans[n - 1][1] + demo.TAIL_S
        track = np.zeros(int(total * rate) + 1, dtype=np.float32)
        for clip, (start, _) in zip(clips[:n], spans[:n]):
            at = int(start * rate)
            track[at:at + len(clip)] = clip
        vid = f"talk-{minutes:02d}m"
        path = out / f"{vid}.mp4"
        duration = render(demo, lines[:n], spans[:n], track, path, cache)
        video_s = probe_video_seconds(path)
        if abs(video_s - duration) > 0.5:
            sys.exit(f"{path}: the picture runs {video_s:.1f} s and the sound {duration:.1f} s")
        reference = [{"start": s, "end": e, "text": line["text"]}
                     for line, (s, e) in zip(lines[:n], spans[:n])]
        (out / f"{vid}.lines.json").write_text(json.dumps(reference, indent=2),
                                                encoding="utf-8")
        videos[vid] = {
            "id": vid, "file": f"media/{vid}.mp4", "sha256": sha256(path),
            "seconds": round(duration, 2), "lines": n, "language": "en", "speakers": 1,
            "reference": f"media/{vid}.lines.json",
            "source": f"benchmarks/script_en.txt read by Microsoft Edge {VOICE} (edge-tts); "
                      "slides drawn by benchmarks/make_media.py. Made for this benchmark.",
        }
        print(f"{path}: {duration / 60:.1f} min, {n} lines")
    manifest["videos"] = sorted(videos.values(), key=lambda v: v["seconds"])
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
