"""Make Voxa's demo clip from scratch: our own script, slides drawn here, and a synthetic voice.

Nothing in it is filmed or borrowed, so it can be shown and shared anywhere. It writes:

    <out>/original.mp4              the English clip (1280x720, 30 fps)
    <out>/lines.json                when each line is spoken, in seconds
    <out>/translation_<lang>.json   a translation per language, on the same timings, for
                                    `voxa original.mp4 --target_lang <lang> --translation ...`

Usage::

    python scripts/make_demo.py --out demo_build                    # Gemini narrates
    python scripts/make_demo.py --out demo_build --narrator edge    # no key needed

Needs ffmpeg and Pillow, and either GEMINI_API_KEY in the environment (Gemini TTS, the
default) or edge-tts. The translations are written by hand, so the demo doesn't depend on a
translation service.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT, FPS = 1280, 720, 30
RATE = 24000
LEAD_S, GAP_S, TAIL_S = 0.6, 0.7, 0.9

BACKGROUND = (10, 10, 11)
SURFACE = (24, 24, 27)
TEXT = (231, 231, 234)
MUTED = (161, 161, 170)
ACCENT = (56, 189, 248)

# (what is said, the slide's title, the slide's line under it)
LINES = [
    ("Hi! This short clip was made just for the Voxa demo.",
     "A demo made for Voxa", "Nothing in it is borrowed"),
    ("The pictures and the script are ours, so anyone can use them.",
     "Our own script and pictures", "Free to show and share"),
    ("Voxa writes down what I say, translates every line, and says it again in a new voice.",
     "Listen  ·  Translate  ·  Speak", "One pass, every line"),
    ("And each new line starts right where mine did, so the dub stays in sync.",
     "Every line in sync", "Each line starts where the original did"),
]

TRANSLATIONS = {
    "az": [
        "Salam! Bu qısa video yalnız Voxa demosu üçün hazırlanıb.",
        "Şəkillər və mətn bizimdir, hər kəs istifadə edə bilər.",
        "Voxa dediklərimi yazır, tərcümə edir və yeni səslə deyir.",
        "Hər sətir orijinalla eyni anda başlayır, səs sinxron qalır.",
    ],
    "tr": [
        "Merhaba! Bu kısa video sadece Voxa demosu için hazırlandı.",
        "Görseller ve metin bize ait, bu yüzden herkes kullanabilir.",
        "Voxa söylediklerimi yazıya döküyor, her satırı çeviriyor ve yeni bir sesle "
        "yeniden söylüyor.",
        "Her yeni satır da benimkinin başladığı yerde başlıyor, böylece dublaj senkron kalıyor.",
    ],
    "fr": [
        "Bonjour ! Cette courte vidéo a été faite rien que pour la démo de Voxa.",
        "Les images et le texte sont à nous, donc tout le monde peut les utiliser.",
        "Voxa écrit ce que je dis, traduit chaque phrase et la redit avec une nouvelle voix.",
        "Et chaque nouvelle phrase commence là où la mienne commençait, donc le doublage "
        "reste synchronisé.",
    ],
    "ru": [
        "Привет! Этот короткий ролик сделан специально для демонстрации Voxa.",
        "Картинки и текст наши, так что ими может пользоваться кто угодно.",
        "Voxa записывает то, что я говорю, переводит каждую фразу и произносит её заново "
        "другим голосом.",
        "И каждая новая фраза начинается там же, где начиналась моя, поэтому дубляж остаётся "
        "синхронным.",
    ],
    "es": [
        "¡Hola! Este vídeo corto se hizo solo para la demo de Voxa.",
        "Las imágenes y el guion son nuestros, así que cualquiera puede usarlos.",
        "Voxa escribe lo que digo, traduce cada frase y la vuelve a decir con una voz nueva.",
        "Y cada frase nueva empieza justo donde empezaba la mía, así que el doblaje sigue "
        "sincronizado.",
    ],
    "de": [
        "Hallo! Dieser kurze Clip wurde nur für die Voxa-Demo gemacht.",
        "Die Bilder und der Text sind von uns, also darf sie jeder verwenden.",
        "Voxa schreibt auf, was ich sage, übersetzt jede Zeile und spricht sie mit einer neuen "
        "Stimme noch einmal.",
        "Und jede neue Zeile beginnt genau dort, wo meine begonnen hat, deshalb bleibt die "
        "Synchronisation im Takt.",
    ],
}


def font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    names = (["segoeuib.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf"] if bold
             else ["segoeui.ttf", "DejaVuSans.ttf", "Arial.ttf"])
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


async def speak(text: str, voice: str, path: Path, tries: int = 5) -> None:
    """Edge now and then answers a request with no audio; asked again, it says the line."""
    import edge_tts
    for attempt in range(tries):
        try:
            await edge_tts.Communicate(text, voice).save(str(path))
            return
        except edge_tts.exceptions.NoAudioReceived:
            if attempt == tries - 1:
                raise
            await asyncio.sleep(1.5 * (attempt + 1))


GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"


def speak_gemini(text: str, voice: str, path: Path, model: str, locale: str = "en-US",
                 tries: int = 5) -> None:
    """Say `text` with Gemini TTS into a WAV file. The key is read from GEMINI_API_KEY."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        sys.exit("Gemini narration needs GEMINI_API_KEY in the environment "
                 "(or use --narrator edge)")
    body = json.dumps({
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
            "languageCode": locale,
            "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}},
    }).encode()
    for attempt in range(tries):
        request = urllib.request.Request(GEMINI_URL.format(model), data=body, headers={
            "x-goog-api-key": key, "Content-Type": "application/json"})
        try:
            reply = json.load(urllib.request.urlopen(request, timeout=180))
            part = reply["candidates"][0]["content"]["parts"][0]["inlineData"]
            break
        except (urllib.error.HTTPError, urllib.error.URLError, KeyError, IndexError):
            if attempt == tries - 1:
                raise
            time.sleep(2 * (attempt + 1))
    audio = base64.b64decode(part["data"])
    if "wav" not in part["mimeType"]:          # raw 16-bit PCM at 24 kHz
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(audio)
        audio = out.getvalue()
    path.write_bytes(audio)


def decode(path: Path) -> np.ndarray:
    """Mono float32 at RATE, by way of ffmpeg."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE),
                          "-f", "f32le", "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def voice_track(narrator: str, voice: str, model: str,
                work: Path) -> tuple[np.ndarray, list[dict]]:
    """The narration and when each line starts and ends."""
    clips = []
    for i, (text, _, _) in enumerate(LINES):
        if narrator == "gemini":
            clip = work / f"line_{i}.wav"
            speak_gemini(text, voice, clip, model)
        else:
            clip = work / f"line_{i}.mp3"
            asyncio.run(speak(text, voice, clip))
        clips.append(decode(clip))
    total = LEAD_S + sum(len(c) / RATE for c in clips) + GAP_S * (len(clips) - 1) + TAIL_S
    track = np.zeros(int(total * RATE) + 1, dtype=np.float32)
    timings, at = [], LEAD_S
    for clip, (text, _, _) in zip(clips, LINES):
        start = int(at * RATE)
        track[start:start + len(clip)] = clip
        timings.append({"start": round(at, 3), "end": round(at + len(clip) / RATE, 3),
                        "text": text})
        at += len(clip) / RATE + GAP_S
    return track, timings


def frame(t: float, timings: list[dict], duration: float) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(img)

    # The wordmark: a small wave and the name.
    for k, h in enumerate((10, 22, 34, 22, 10)):
        x = 56 + k * 9
        draw.rounded_rectangle((x, 60 - h // 2, x + 5, 60 + h // 2), 2, fill=ACCENT)
    draw.text((112, 60), "Voxa", font=font(30, bold=True), fill=TEXT, anchor="lm")
    draw.text((WIDTH - 56, 60), "demo", font=font(22), fill=MUTED, anchor="rm")

    # The slide of the line being said, else of the one said last.
    current = 0
    for i, line in enumerate(timings):
        if t >= line["start"] - 0.25:
            current = i
    _, title, sub = LINES[current]
    speaking = timings[current]["start"] <= t <= timings[current]["end"]
    draw.text((WIDTH // 2, HEIGHT // 2 - 30), title, font=font(64, bold=True), fill=TEXT,
              anchor="mm")
    draw.text((WIDTH // 2, HEIGHT // 2 + 40), sub, font=font(30), fill=MUTED, anchor="mm")

    # A level meter that moves while a line is spoken.
    for k in range(9):
        h = 6 + (int(26 * abs(np.sin(t * 9 + k * 0.8))) if speaking else 0)
        x = WIDTH // 2 - 4 * 14 + k * 14
        draw.rounded_rectangle((x, 470 - h // 2, x + 7, 470 + h // 2), 3,
                               fill=ACCENT if speaking else SURFACE)

    # The timeline: each line's span, the one being said lit, and the playhead.
    left, right, y = 56, WIDTH - 56, HEIGHT - 70
    draw.rounded_rectangle((left, y - 3, right, y + 3), 3, fill=SURFACE)
    scale = (right - left) / duration
    for i, line in enumerate(timings):
        x0, x1 = left + line["start"] * scale, left + line["end"] * scale
        lit = i == current and speaking
        draw.rounded_rectangle((x0, y - 9, x1, y + 9), 5, fill=ACCENT if lit else (40, 40, 46))
    px = left + min(t, duration) * scale
    draw.rectangle((px - 1, y - 16, px + 1, y + 16), fill=TEXT)
    draw.text((left, y + 26), f"{t:4.1f} s", font=font(20), fill=MUTED, anchor="lm")
    return img


def render(track: np.ndarray, timings: list[dict], out: Path, work: Path) -> None:
    wav = work / "voice.wav"
    sf.write(wav, track, RATE)
    duration = len(track) / RATE
    frames = int(duration * FPS)
    encoder = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "-", "-i", str(wav),
         "-c:v", "libx264", "-preset", "slow", "-crf", "24", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out)],
        stdin=subprocess.PIPE)
    for n in range(frames):
        encoder.stdin.write(frame(n / FPS, timings, duration).tobytes())
    encoder.stdin.close()
    if encoder.wait() != 0:
        sys.exit("ffmpeg failed to encode the demo")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="demo_build", help="where to write the clip")
    ap.add_argument("--narrator", choices=["gemini", "edge"], default="gemini",
                    help="who narrates (default: gemini, needs GEMINI_API_KEY)")
    ap.add_argument("--voice", default=None,
                    help="the narrator's voice (default: Charon for Gemini, "
                         "en-US-AndrewNeural for Edge)")
    ap.add_argument("--gemini-model", default="gemini-3.8-flash-tts",
                    help="the Gemini TTS model (default: gemini-3.8-flash-tts)")
    args = ap.parse_args()
    voice = args.voice or ("Charon" if args.narrator == "gemini" else "en-US-AndrewNeural")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        track, timings = voice_track(args.narrator, voice, args.gemini_model, Path(tmp))
        render(track, timings, out / "original.mp4", Path(tmp))
    (out / "lines.json").write_text(json.dumps(timings, indent=2), encoding="utf-8")
    for lang, texts in TRANSLATIONS.items():
        lines = [{"start": t["start"], "end": t["end"], "text": text}
                 for t, text in zip(timings, texts)]
        (out / f"translation_{lang}.json").write_text(
            json.dumps(lines, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{out / 'original.mp4'}: {len(track) / RATE:.1f} s, {len(timings)} lines")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
