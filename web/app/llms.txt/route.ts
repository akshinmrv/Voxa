import { DOWNLOAD_PATH, SITE } from "@/lib/site";

// llms.txt — a concise, factual brief for AI answer engines (GEO §27). It says what the
// README says; keep the two in step when either changes.
// Extensionless-safe: `.txt` is excluded from the i18n proxy matcher.
export const dynamic = "force-static";

export function GET() {
  const body = `# Voxa

> Voxa is a free, open-source (MIT) app that dubs a video into another language on your own
> computer. It transcribes the video with Whisper, translates what was said, speaks the
> translation in a new voice and mixes it back under the picture. Every translated line starts
> where the original line started, so the dub stays with the speaker for the whole video.

## Key facts
- Licence: MIT. The engines and models it drives have terms of their own; the README's
  "Commercial use" table says which allow commercial use.
- Made by ${SITE.author.name} at ${SITE.org.name}, in Baku.
- Runs on the user's own computer: no account, no telemetry. Once a day it asks PyPI whether a
  newer version exists (VOXA_NO_UPDATE_CHECK=1 turns that off).
- The default engines are free and need no API key: Whisper, Google translation, Microsoft Edge
  voices.
- Transcription: Whisper, or faster-whisper (2 to 4 times quicker).
- Translation: Google, OpenAI, Anthropic, OpenRouter, or Ollama (local).
- Speech: Microsoft Edge voices, OpenAI, Piper (offline), or any server with OpenAI's speech API
  (--openai-tts-base-url).
- Voice cloning: Chatterbox, VoxCPM2, XTTS.
- Extras: a voice per speaker (pyannote), the original's music kept (Demucs), subtitles in the
  video, a quality gate that listens back to every line.
- Timing: each line starts where its original started. A long line uses the pause after it,
  then plays faster, never past 1.25 times; it may start the next line up to 0.4 s late, which
  the next pause takes back. A line that still doesn't fit is said again in fewer words by the
  LLM translator. Nothing that is said is cut off. It does not lip-sync.
- Voxa Studio is the desktop app: a window of its own on Windows and macOS, the browser on Linux.
  It can dub the first 20 seconds as a preview, stop after translating so the lines can be
  corrected, and voice again only the lines that changed.
- Fully offline is possible with Ollama and a local voice, once the models are on disk.
- Interface in English, Azerbaijani and Turkish.

## Install
- Windows: VoxaSetup.exe, ${SITE.url}${DOWNLOAD_PATH} (11 MB; installs for one user without
  administrator rights, brings the Python it needs and FFmpeg if missing, then downloads about
  1 GB more, mostly PyTorch). It is not code-signed yet, so Windows may warn.
- Windows, one line: irm ${SITE.url}/install.ps1 | iex
- macOS / Linux, one line: curl -fsSL ${SITE.url}/install.sh | sh
- With Python 3.10 to 3.14 and FFmpeg already installed: pipx install "voxa-dub[studio]"
  (the PyPI package is voxa-dub, not voxa; the command it installs is voxa)
- Docker: ghcr.io/akshinmrv/voxa
- Then: voxa studio (the app), or voxa talk.mp4 --target_lang ru (the command line)

## Links
- Repository: ${SITE.repo}
- Website: ${SITE.url}
- Install guide: ${SITE.repo}/blob/main/docs/INSTALL.md
- Usage guide: ${SITE.repo}/blob/main/docs/USAGE.md
- Package: https://pypi.org/project/voxa-dub/
`;

  return new Response(body, {
    headers: { "Content-Type": "text/plain; charset=utf-8" },
  });
}
