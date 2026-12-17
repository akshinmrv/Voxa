# Third-Party Notices

**Voxa** is released under the [MIT License](LICENSE).

The Python package (`pip install voxa-dub`) contains only Voxa's own two modules — **no model
weights and no third-party source code**. Voxa orchestrates tools and models that you install and
run yourself. Their licences are their own, and some are **more restrictive than Voxa's MIT
licence** — including several of the speech voices Voxa downloads for you. The container image is
a different case: it bundles system packages (see §7); so, in a smaller way, does the Windows
installer (§6).

Read this file before using Voxa commercially.

---

## 1. Quick answer: what is safe for commercial use?

| Configuration | Commercially usable? | Why |
|---|:---:|---|
| `--tts openai` + `--translator openai` / `anthropic` | ✅ Yes | Paid APIs under the provider's commercial terms |
| `--tts gemini` | ✅ Yes | Google's Gemini API terms; on the free tier Google may use what you send to improve its products (see §5) |
| `--tts piper` | ⚠️ **Depends on the voice** | 11 of the 15 default voices allow it; the Japanese, Korean and Turkish voices do not, and the Chinese one is unknown. Most were fine-tuned from a voice licensed for research only (see §4.1) |
| `--translator ollama` | ⚠️ **Depends on the model** | The default, `llama3`, allows it under conditions (see §4.3) |
| `--tts edge` (default) | ⚠️ Grey area | Uses an **unofficial** Microsoft endpoint (see §3) |
| `--translator google` (default) | ⚠️ Grey area | Uses an **unofficial** Google endpoint (see §3) |
| `--tts chatterbox` | ✅ Yes | MIT weights; every clip carries an inaudible watermark (see §4.7) |
| `--tts voxcpm` | ✅ Yes | Apache-2.0 code and weights; its model card forbids impersonation (see §4.7) |
| `--whisper-backend gigaam` | ✅ Yes | MIT code and weights (see §4.7) |
| `--separate` | ⚠️ Unclear | Demucs' code is MIT, but its weights have no licence; part of their training data was for research only (see §4.7) |
| `--tts xtts` | ❌ **No** | XTTS-v2 model weights are **non-commercial only** (see §4.4) |
| `--openai-tts-base-url` (self-hosted) | ⚠️ **Depends on the model** | The server's model decides: Chatterbox is MIT, VoiceStudio's default OmniVoice is non-commercial (see §4.6) |

> **Offline is not the same as commercially clean.** `--translator ollama --tts piper` sends
> nothing over the network, but whether you may use the result commercially depends on the voice
> for your target language and the LLM you run.

> **The default configuration (`--tts edge --translator google`) is convenient for personal use
> but is NOT recommended for a commercial product.** Prefer `openai`/`anthropic` translation and
> `openai` synthesis, or a self-hosted OpenAI-compatible endpoint whose model licence you have
> checked.

---

## 2. Runtime dependencies

Licences below were read from each package's PyPI metadata and, where the two disagree, the
licence file the package ships (October 2026).

### Required — installed by `pip install voxa-dub`

| Package | Role | License |
|---|---|---|
| [openai-whisper](https://github.com/openai/whisper) | Speech recognition | MIT |
| [edge-tts](https://github.com/rany2/edge-tts) | Default TTS engine | **LGPL-3.0** |
| [deep-translator](https://github.com/nidhaloff/deep-translator) | Google translation backend | Apache-2.0 (the licence file it ships; its metadata says MIT) |
| [openai](https://github.com/openai/openai-python) | OpenAI API client | Apache-2.0 |
| [torch](https://github.com/pytorch/pytorch) | Inference runtime | BSD-3-Clause (bundled components under other permissive licences) |
| [soundfile](https://github.com/bastibe/python-soundfile) | Audio I/O | BSD-3-Clause (libsndfile: LGPL) |
| [noisereduce](https://github.com/timsainb/noisereduce) | Source-audio denoising | MIT |
| [numpy](https://numpy.org/) | Numerics | BSD-3-Clause |
| [tqdm](https://github.com/tqdm/tqdm) | Progress bars | MPL-2.0 AND MIT |
| [requests](https://requests.readthedocs.io/) | Ollama HTTP calls | Apache-2.0 |

### Optional — installed only with an extra

| Package | Extra | Enables | License |
|---|---|---|---|
| [piper-tts](https://github.com/OHF-Voice/piper1-gpl) | `[piper]` | `--tts piper` | **GPL-3.0-or-later** |
| [coqui-tts](https://github.com/idiap/coqui-ai-TTS) | `[xtts]` | `--tts xtts` | MPL-2.0 (toolkit only — see §4.4 for the weights) |
| [torchaudio](https://github.com/pytorch/audio) | `[xtts]` | `--tts xtts` | BSD-2-Clause |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | `[faster]` | `--whisper-backend faster` | MIT |
| [anthropic](https://github.com/anthropics/anthropic-sdk-python) | `[anthropic]` | `--translator anthropic` | Apache-2.0 |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | `[url]` | Dubbing from a URL | Unlicense |
| [pyannote.audio](https://github.com/pyannote/pyannote-audio) | `[diarize]` | `--diarize` | MIT (see §4.5 for the models) |
| [fastapi](https://github.com/fastapi/fastapi) · [uvicorn](https://github.com/Kludex/uvicorn) · [python-multipart](https://github.com/Kludex/python-multipart) | `[serve]` | `voxa serve` | MIT · BSD-3-Clause · Apache-2.0 |
| [pywebview](https://github.com/r0x0r/pywebview), with [pythonnet](https://github.com/pythonnet/pythonnet) and [clr-loader](https://github.com/pythonnet/clr-loader) on Windows and [PyObjC](https://github.com/ronaldoussoren/pyobjc) on macOS | `[studio]` | `voxa studio` in a window of its own | BSD-3-Clause · MIT · MIT · MIT |

### The console

The package ships the operator console (`voxa serve`, `voxa studio`) as a static build of
`web/`. Its JavaScript bundles npm packages — Next.js, React, next-intl and the rest under MIT,
lucide-react under ISC, class-variance-authority under Apache-2.0 — and it carries the Inter and
JetBrains Mono fonts, under the SIL Open Font License 1.1.

### ⚠️ Copyleft dependencies you should know about

- **`edge-tts` is LGPL-3.0** and is a required dependency. Importing it without modification is
  generally compatible with an MIT application, provided users remain able to replace the library.
  Do not vendor a modified copy without complying with the LGPL.
- **`piper-tts` is GPL-3.0-or-later** (since 1.3.0, when development moved to
  [OHF-Voice/piper1-gpl](https://github.com/OHF-Voice/piper1-gpl); versions up to 1.2.0 were MIT).
  Voxa runs the `piper` program as a separate process and neither imports nor links it, so Voxa's
  own code stays MIT. The GPL governs `piper-tts` itself: if you redistribute an environment that
  includes it, that copy comes with the GPL's obligations. The older MIT releases are not a
  practical alternative — they depend on `piper-phonemize`, which has no Windows wheels and no Linux
  wheels for Python 3.12 or later.

> **Removed:** Voxa used to require `pysrt` (GPL-3.0) for a single call — reading back the
> subtitle file it had just written itself. That call was replaced with a small built-in SubRip
> parser, so **no GPL-licensed package is required to run Voxa.**

---

## 3. Unofficial service endpoints

Two default backends talk to endpoints that are **not officially published APIs**:

- **`edge-tts`** speaks to Microsoft's internal Edge "Read Aloud" speech service. It is not a
  supported public API, has no SLA, and can break without notice — versions below `7.0` are
  already rejected with HTTP 403. For a supported, commercially licensed equivalent, use
  Azure Cognitive Services Speech.
- **`deep-translator`'s Google backend** scrapes the public Google Translate web endpoint. It is
  not the paid Google Cloud Translation API, and it rate-limits heavy use.

Using them is your decision and your risk. For production or commercial work, prefer an official,
paid API (OpenAI / Anthropic for translation; OpenAI TTS, Gemini TTS or Azure Speech for synthesis).

---

## 4. Models and voices

Voxa downloads models at runtime; it never ships weights.

### 4.1 Piper voices

`--tts piper` picks one voice per target language and downloads it from
[rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices) on first use. Each voice's
model card gives its licence as that of the recordings it was trained on. Whether a dataset's
licence carries over to a model trained on it — and to audio that model produces — is not settled
law; the table takes the cautious reading and treats the voice as bound by it. Voxa names the
licence when it picks the voice, and warns when the voice isn't cleared for commercial use.

| Language | Voice | Licence | Commercial use | Fine-tuned from |
|---|---|---|:---:|---|
| English | `en_US-kristin-medium` | Public domain (LibriVox) | ✅ | — trained from scratch |
| German | `de_DE-thorsten-medium` | CC0 | ✅ | `en_US-lessac` |
| Spanish | `es_ES-davefx-medium` | CC0 | ✅ | `en_US-lessac` |
| Dutch | `nl_NL-pim-medium` | CC0 | ✅ | `en_US-lessac` |
| Polish | `pl_PL-darkman-medium` | CC0 | ✅ | `en_US-lessac` |
| Russian | `ru_RU-denis-medium` | CC0 | ✅ | `en_US-lessac` |
| Ukrainian | `uk_UA-ukrainian_tts-medium` | CC0 | ✅ | — trained from scratch |
| French | `fr_FR-siwis-medium` | CC BY 4.0 | ✅ with attribution | `en_US-lessac` |
| Portuguese | `pt_BR-edresson-low` | CC BY 4.0 | ✅ with attribution | `en_US-ryan` |
| Vietnamese | `vi_VN-vais1000-medium` | CC BY 4.0 | ✅ with attribution | `en_US-lessac` |
| Italian | `it_IT-riccardo-x_low` | M-AILABS (BSD-style, commercial use permitted) | ✅ keep the notice | — trained from scratch |
| Japanese | `ja_JP-hi_fi_captain-medium` | CC BY-NC-SA 4.0 | ❌ non-commercial | LibriTTS-R base model |
| Korean | `ko_KR-kss-medium` | CC BY-NC-SA 4.0 | ❌ non-commercial | LibriTTS-R base model |
| Turkish | `tr_TR-dfki-medium` | CC BY-NC-SA 4.0 | ❌ non-commercial | `en_US-lessac` |
| Chinese | `zh_CN-huayan-x_low` | Unknown | ❓ not cleared | — trained from scratch |

**Fine-tuned voices.** Most of these voices were not trained from scratch: they started from an
English Piper voice and were then trained further on recordings in their own language. The
Licence column, like the model card, gives the licence of those recordings. The voices they
started from are licensed more narrowly: `en_US-lessac` was trained on the Blizzard 2013 Lessac
data, which is licensed for research only, and `en_US-ryan` on RyanSpeech, CC BY-NC-SA 4.0.
Whether that licence also binds a voice fine-tuned from them is an open question, and the table
does not apply it. If you need to rule that risk out, the voices trained from scratch on
permissively licensed recordings are the English, Ukrainian and Italian ones.

There is currently no permissively licensed Piper voice for Japanese, Korean or Turkish. Chinese
has one, `zh_CN-chaowen-medium` (CC0), but it needs piper-tts's optional Chinese dependencies
(`piper-tts[zh]`), which Voxa does not install, so Voxa keeps `huayan`. For commercial work in
those languages — or wherever the fine-tuning question matters to you — use `--tts openai` or a
self-hosted engine whose licence fits.

Before Voxa 1.10, the English, Russian and Vietnamese voices were `en_US-lessac-medium` (research
licence), `ru_RU-ruslan-medium` and `vi_VN-vivos-x_low` (both CC BY-NC-SA 4.0).

For a CC BY voice, credit it where you publish the audio, e.g. *"Voice: Piper fr_FR-siwis (SIWIS
dataset, CC BY 4.0)"*.

### 4.2 Speech recognition

| Model | Licence | Commercial use |
|---|---|:---:|
| Whisper weights (OpenAI) | MIT | ✅ |
| faster-whisper conversions (`Systran/faster-whisper-*`) | MIT | ✅ |

### 4.3 Translation with Ollama

Ollama itself is MIT, but each model has its own licence. The default, `--ollama_model llama3`, is
under the **Meta Llama 3 Community License**: commercial use is allowed (unless your products
exceed 700 million monthly active users), on condition that you follow Meta's Acceptable Use
Policy and display "Built with Meta Llama 3" in a product built with it. That is a licence with
conditions, not a permissive one. To use a different model, pass `--ollama_model` and check its
licence on its Ollama or Hugging Face page.

### 4.4 XTTS

| Model | Licence | Commercial use |
|---|---|:---:|
| **XTTS-v2 weights (Coqui)** | **Coqui Public Model License (CPML) 1.0** | ❌ **Non-commercial only** |

Coqui Inc. **ceased operations in January 2024**. Consequences:

1. The original `TTS` PyPI package is **unmaintained**. Voxa's optional extra installs the
   community-maintained fork [`coqui-tts`](https://github.com/idiap/coqui-ai-TTS) instead.
2. The XTTS-v2 **model weights remain under CPML, which permits non-commercial use only**, and
   because the company no longer exists, **there is no party from whom a commercial license can
   be obtained.**
3. Its declared dependency bounds are loose, so `pip` can pick a `transformers` that `coqui-tts`
   does not work with — the tell is an `ImportError` on `import TTS` (e.g. `isin_mps_friendly` or
   `is_torchcodec_available`). Pin a compatible one; `pip install "transformers==4.53.0"` worked at
   the time of writing, and it coexists with the `[diarize]` extra's `pyannote`.

If you need voice cloning for a commercial product, XTTS is not a viable path. Consider an
MIT-licensed alternative such as [Chatterbox](https://github.com/resemble-ai/chatterbox), served
behind an OpenAI-compatible endpoint (see §4.6).

### 4.5 Speaker diarization

| Model | Licence | Commercial use |
|---|---|:---:|
| `pyannote/speaker-diarization-3.1` (pipeline) | MIT, access-gated on Hugging Face | ✅ |
| `pyannote/segmentation-3.0` | MIT, access-gated on Hugging Face | ✅ |
| `pyannote/wespeaker-voxceleb-resnet34-LM` (speaker embeddings, loaded by the pipeline) | CC BY 4.0 | ✅ with attribution |

You accept the gated models' terms once and pass a token (`--hf-token` / `HF_TOKEN`). The gate is
access control, not a commercial restriction — unlike the XTTS weights, none of these has a
non-commercial clause; the embedding model asks for credit. `--diarize` is an optional extra
(`voxa-dub[diarize]`) and is off by default.

### 4.6 Self-hosted speech servers

`--openai-tts-base-url` sends speech requests to a server you run yourself. Voxa talks to it over
HTTP as a separate program and contains none of its code, so the server's own licence does not
change Voxa's. **What you may do with the dub depends on the model the server runs**, not on the
server:

| Server | Server licence | Model | Model licence | Commercial use |
|---|---|---|---|:---:|
| [Chatterbox-TTS-Server](https://github.com/devnen/Chatterbox-TTS-Server) | MIT | [Chatterbox](https://github.com/resemble-ai/chatterbox) | MIT | ✅ |
| [VoiceStudio](https://github.com/debpalash/VoiceStudio) | AGPL-3.0 | OmniVoice (its default) | CC BY-NC (training data) | ❌ non-commercial |
| VoiceStudio | AGPL-3.0 | MOSS-TTS-Nano, VoxCPM2, CosyVoice 3 | Apache-2.0 | ✅ |

Both servers can mark their audio with an inaudible watermark: Chatterbox does it for every output
(Resemble AI's PerTh), and VoiceStudio uses Meta's AudioSeal. VoiceStudio's AGPL obligations
apply to VoiceStudio itself — for example if you modify it and let others use it over a network —
not to Voxa or to audio you generate with it.

### 4.7 Engines in environments of their own (`voxa engines`)

`voxa engines install <engine>` (or the console's Models page) puts an engine and everything it
depends on in a separate environment under `~/.voxa/engines`. Voxa runs it as a separate
program and imports none of it.

| Engine | Package | Model weights | Commercial use |
|---|---|---|:---:|
| Chatterbox Multilingual | [`chatterbox-tts`](https://github.com/resemble-ai/chatterbox), MIT | MIT | ✅ |
| Demucs (`--separate`) | [`demucs`](https://github.com/adefossez/demucs), MIT | None stated | ⚠️ Unclear |
| GigaAM Multilingual (`--whisper-backend gigaam`) | [`gigaam`](https://github.com/salute-developers/GigaAM), MIT | MIT | ✅ |
| VoxCPM2 | [`voxcpm`](https://github.com/OpenBMB/VoxCPM), Apache-2.0 | Apache-2.0 | ✅ |

Chatterbox marks every clip it makes with Resemble AI's PerTh watermark, which is inaudible and
survives compression; a detector can tell the audio was generated. Its environment also
installs PyTorch, transformers, diffusers and Gradio under their own licences.

Demucs takes the speech out of the original so that `--separate` can keep its music and
effects. Its README says the licence of the weights "is not clear", because part of their
training data, MUSDB, was released for research only, and the rest is Meta's own; its author
can't clarify it further. An MIT tag on one of its Hugging Face model cards was questioned in
August 2026; the cards now state no licence. Voxa uses the default `htdemucs` model, which the first separation
downloads from Hugging Face (about 80 MB). Its environment also installs PyTorch and numpy
under their own licences.

GigaAM, by Sber's SberDevices, transcribes 21 languages. Its code and its `multilingual_v2_rnnt`
weights are MIT, as its repository and Hugging Face model card state. It isn't on PyPI, so Voxa
installs it from its GitHub repository at a fixed commit. The first transcription with it
downloads the model and its voice activity detector from Sber's own servers
(cdn.chatwm.opensmodel.sberdevices.ru, about 1.6 GB). Its environment also installs PyTorch,
torchaudio, ONNX Runtime, Hydra and SentencePiece under their own licences.

VoxCPM2's weights are Apache-2.0, as its Hugging Face model card states, and its authors call it
free for commercial use; the speech it was trained on (over 2 million hours) isn't published. The
card forbids using it for impersonation, fraud or disinformation, and asks that what it makes be
labelled as AI-generated. The first dub with it downloads the model from Hugging Face (about 5
GB). Its environment also installs PyTorch, transformers, Gradio, FunASR and ModelScope under
their own licences.

---

## 5. External APIs

`--translator openai`, `--translator anthropic`, `--tts openai` and `--tts gemini` send your
transcript and/or text to third-party services under their own terms of service and pricing.
Voxa never transmits your API keys anywhere except to the corresponding provider.

`--tts gemini` sends each translated line to Google's Gemini API. Under Google's terms, content
sent through the free tier may be used to improve Google's products; the paid tier's is not.
Check the [Gemini API terms](https://ai.google.dev/gemini-api/terms) before you dub material
you can't share.

For a pipeline that sends nothing over the network, use:

```bash
voxa video.mp4 --translator ollama --tts piper
```

— and check §4.1 and §4.3 before using its output commercially.

---

## 6. Windows installer

`VoxaSetup.exe`, attached to each GitHub release, is made with [NSIS](https://nsis.sourceforge.io/)
(zlib licence) and carries [uv](https://github.com/astral-sh/uv) (MIT or Apache-2.0) and Voxa's
icon. Everything else it installs, it downloads from PyPI and python.org's builds as uv fetches
them, under the licences in §2: Voxa with its `[serve]` and `[studio]` extras, and the Python it
runs on. When FFmpeg is missing it asks winget for `Gyan.FFmpeg`, a GPL build, as the one-line
installer does.

## 7. Container image

The image published at `ghcr.io/akshinmrv/voxa` is a redistribution of third-party software, not
just of Voxa. It is built from `python:3.12-slim` (Debian) and contains, among other packages:

- **FFmpeg from Debian**, which Debian builds with GPL components enabled (`--enable-gpl`), so the
  copy in the image is under the GPL;
- the required Python dependencies listed in §2 (including LGPL-3.0 `edge-tts`), a CPU build of
  `torch`, and the `[serve]` extra;
- the console, as in the wheel (see §2), and [uv](https://github.com/astral-sh/uv) (MIT or
  Apache-2.0), which `voxa engines install` uses to make the engines' environments.

It does not include `piper-tts`, `coqui-tts`, any engine from §4.7 or any model weights;
engines installed in the container go into `/engines`; Whisper models are downloaded
at runtime into `/cache`. The image's `org.opencontainers.image.licenses="MIT"` label describes
Voxa's own code. Each Debian package's licence is in `/usr/share/doc/<package>/copyright`, and its
source is available from Debian.

---

*If you believe any license above is stated incorrectly, please open an issue — accuracy here
matters more than convenience.*
