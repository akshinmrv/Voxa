# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.5.2] - 2026-12-26

### Fixed

- A video with an apostrophe in its name ("… Like They're Fixed Levels") no longer fails every
  dub at "Concatenating audio segments". The list ffmpeg joins the voiced lines from put each
  path in single quotes, and the apostrophe ended the path early, so ffmpeg looked for a file
  that wasn't there and starting the dub again failed the same way. The path is now escaped the
  way ffmpeg reads it, and the list is written in UTF-8 whatever the system's locale.

## [2.5.1] - 2026-12-21

### Fixed

- A broken or missing edge-tts no longer stops a dub that doesn't use Edge. Voxa counted it
  among the required packages, so when a package edge-tts imports wouldn't load (an install
  whose aiohttp had lost its modules), every dub, a Chatterbox one too, stopped with "Missing
  required packages: edge_tts". Now only an Edge dub stops, before it starts, saying which
  package won't load and the command that reinstalls Voxa; `voxa doctor` says the same on
  its Edge row.

## [2.5.0] - 2026-12-21

### Added

- **Chatterbox on RTX 50 and other Blackwell cards** (audit F-09). Its PyTorch 2.6 has nothing
  for them, so it ran on the CPU. Now the install tries a newer PyTorch (2.7 or 2.8) in its
  place there, and keeps it only if Chatterbox loads on the GPU and says a test sentence; if
  not, the CPU as before. `voxa doctor` and the engine's card say where it computes and with
  which PyTorch. On an RTX 5090 the install picked PyTorch 2.8 by itself, and Chatterbox
  spoke 12 Turkish lines in 0.22 s per second of speech, heard by Whisper as well as on an
  A100. A one-word line ("Evet.") sometimes runs on, with 2.6 and 2.8 alike.
- **Uploads in chunks** (audit F-07): the console sends a video as soon as it is chosen, in
  16 MB chunks, four at a time, each checked by its sha256, and shows how far it is, how fast
  and how long is left. A dropped connection, a reload or a restart of the server loses
  nothing: the same file chosen again sends only the chunks the server hasn't got. "Start"
  waits for an upload still going. One request per chunk also keeps a big video under a
  proxy's limit on a request: RunPod's proxy cuts a request bigger than 500 MiB, so a longer
  video could not be uploaded there before, and a 1.5 GB one now is. The API: `POST /api/uploads`, `PUT /api/uploads/{id}/{n}`,
  `GET /api/uploads/{id}`, `POST /api/uploads/{id}/complete`; `/api/upload` stays.
- **A file's own link without yt-dlp**: a direct link to a video, a Google Drive file shared as
  "Anyone with the link", `s3://bucket/key` and presigned S3, Google Cloud and Azure links are
  downloaded by Voxa itself, and a download that stops goes on from where it stopped. A web
  page in place of the file is an error. yt-dlp is still used for sites like YouTube.
- **`voxa cloud setup`** (audit F-10): a server ready for the console in one command. One
  folder for everything (`VOXA_HOME`: the console's dubs, `.env` with a fixed access token,
  the engines, the models' caches), and `voxa-serve.sh`, which starts `voxa serve` again
  whenever it stops. It stops first if `voxa serve` couldn't run. `VOXA_HOME` works without it
  too; unset, nothing moves.
- The console holds a dub in the queue while the disk has less free than 5 GB or twice its
  video (Settings → Performance), and starts it once there is room.
- The jobs page downloads the finished dubs it shows as one ZIP, made as it downloads.
- Settings can remove a dub's files some hours after its video was downloaded (off by
  default). Playing a dub in the console doesn't count as downloading it.
- **A glossary** (audit F-05): `--glossary FILE`, and Settings → Translation in the console.
  Each line is a term kept as it is, or `source => target`. Every translator keeps its terms:
  each is taken out of the line before translation and put back after, a line whose
  translation lost one is translated again, and a suffix is joined as the language joins it
  to a name (`POC'ye` in Turkish, `POC-nın` in Azerbaijani). A line said shorter keeps them
  too. With a translation prompt asking for everything in Turkish, `gpt-5.5` kept 5 of 44 and
  6 of 96 uses of the 50 glossary terms on the test videos, and with the glossary 44 and 96
  (`benchmarks/results/2026-12-20-terms-*.json`).
- The console's job page shows how late the dub's latest line started (`maxDriftMs`).
- **`benchmarks/`, a performance benchmark** (docs/AUDIT-2026-12-08.md, section 7). Three
  English test videos of about 3, 10 and 30 minutes, made from a script written for it.
  `run.py` runs one dub, three at once using every core, and three at once with the thread
  budget. Each run records the steps' times, seconds per line, drift, quality-gate flags,
  memory, GPU use, CPU throttling and threads. It also counts how many of 50 names in a
  glossary transcription heard and translation kept. `run.py report` puts the runs side by
  side in `benchmarks/REPORT.md`.
- `metrics.json` also has the lines a run voiced, the seconds per line, the median and worst
  drift, and how many lines the quality gate flagged.
- The console's jobs carry what their run measured: `metrics` in `GET /api/jobs/{id}` (the
  seconds of each part of the run, lines voiced, seconds per line, quality-gate flags, worst
  drift, device and threads), kept in the job history too (audit F-11).
- `voxa doctor` shows the CPU quota, the cores Voxa sees and the thread budget.
- The benchmark records the whole GPU's peak memory and the CPU quota, labels each run with
  its commit, and shows repeated runs as their mean and range.

### Changed

- **The console runs as many dubs at once as the machine can take** (audit F-08): one per 8
  CPUs and 6 GB of GPU memory, up to 4, and one without an NVIDIA GPU, unless Settings say
  otherwise. On an A100 server with a 31-CPU quota that is 3, and three 10-minute dubs at
  once took 621 s there, against 273 s for one alone (819 s for three, one after another).
  `VOXA_MAX_CONCURRENT_JOBS` raises the ceiling, up to 16.
- **Line budgets follow how fast the voice really speaks** (audit F-06). Each dub records how
  many characters a second its engine spoke the language (`~/.voxa/speech_rates.json`), and
  later dubs budget their lines by the median of the last ten, not 15 for every voice;
  `--speech-rate` still sets it. With an LLM translator, a line too long for its time at that
  rate is said in fewer words before it is voiced, not only after. On an A100, VoxCPM2 spoke
  Turkish at 16.4 to 17.2 characters a second and Chatterbox at 14.3 to 14.5. Over the
  3- and 10-minute videos with both engines, the latest a line started fell from 0, 4221,
  411 and 567 ms to 12, 0, 186 and 412 ms (`benchmarks/results/2026-12-20-1[67]*.json`).
- **The thread budget counts the CPUs a run can really use** (audit F-01). In a container
  `os.cpu_count()` is the host's cores: on a pod with a 31-CPU quota it said 256, so three
  dubs at once took 85 threads each. Voxa now takes the fewest of the cores it sees, its CPU
  affinity and its cgroup CPU quota (v2 `cpu.max` or v1 CFS, on its own cgroup and the ones
  above it), and passes the budget to `OPENBLAS_NUM_THREADS`, `NUMEXPR_NUM_THREADS` and
  `TORCHINDUCTOR_COMPILE_THREADS` as well as `OMP_NUM_THREADS` and `MKL_NUM_THREADS`. Each
  engine worker sets torch's threads from it. A value you set is never overwritten. Off a
  container (Windows, macOS, a desktop Linux) the number is the same as before.
- **The console transcribes with faster-whisper on an NVIDIA GPU** when it is installed
  (audit F-04). Its jobs pass the new `--whisper-backend auto`, which picks faster-whisper there
  and openai-whisper elsewhere, and turns to openai-whisper if faster-whisper fails to start.
  The Studio and the job page name the backend, and a job's metrics (and `metrics.json`) record
  it. `voxa doctor` says when faster-whisper would serve the console on this GPU. The CLI's
  default stays `openai`. On an A100 with the turbo model, faster-whisper transcribed a
  3-minute video in 6 s instead of 15 s and a 10-minute one in 12 to 14 s instead of 26 s,
  and heard as many of the 50 glossary names, or one more
  (`benchmarks/results/2026-12-20-f04-transcription-tr.jsonl`).
- **`voxa serve` keeps VoxCPM2 and Chatterbox loaded between dubs** (audit F-03). The
  server runs their workers (`voxa_engines.pool`) and its dubs use them, so a model loads once
  and dubs running at once share it: one VoxCPM2 worker, and a Chatterbox worker for each dub
  that may run at once, up to three. A worker that dies is started again; one unused for
  10 minutes is closed (`VOXA_ENGINE_IDLE`); `VOXA_NO_ENGINE_POOL=1` turns it off. On an A100
  (`benchmarks/results/2026-12-20-1*.json`), the second of two 3-minute dubs found VoxCPM2
  loaded and voiced its lines in 59 s instead of 128 s, the whole dub taking 72 s instead of
  146 s; three dubs at once held 9.7 GB of the GPU instead of 25 GB and took 8 to 11% less
  time, with as many lines flagged. Three Chatterbox dubs at once took as long as before.
- **VoxCPM2 and Chatterbox voice the next lines while Voxa checks and places the ones before**
  (audit F-02), so the model isn't idle meanwhile. The voicing step took 8% less time with
  VoxCPM2 and 5% less with Chatterbox. Neither model takes a batch, and several threads on one
  model garbled the speech (`benchmarks/engine_concurrency.py`), so lines are still voiced one
  at a time.

### Fixed

- `voxa doctor | head` no longer ends with a `BrokenPipeError` traceback (audit F-12).
- faster-whisper works again with PyAV 19. faster-whisper 1.2.1 opens an audio file with an
  `av.open()` argument PyAV 19 no longer takes, so `--whisper-backend faster` failed, and the
  quality gate's listening check and the check that cuts what an engine says after a line
  failed without a word: with faster-whisper installed, neither had been running. Voxa now
  decodes the audio with FFmpeg and gives faster-whisper the samples.
- Words Whisper made up are dropped before they are translated: a segment with more letters
  than its time could hold (over 40 a second). faster-whisper's turbo heard three to eight of
  them in the last second and a half of the 10-minute test video, 0.02 to 0.08 s long with up
  to 33 letters each, and every line after them started late: by 4.2 s with VoxCPM2.
- The OpenAI translator's default model is `gpt-5.5`. OpenAI retired `gpt-5`, which answered
  404, so `--translator openai` without `--openai_model` left every line untranslated.

## [2.4.0] - 2026-12-18

### Added

- **The console's System page shows what Voxa keeps** (dubs with their work, uploads, the voice
  library, history) and how much the disk has free, and removes the dubs that ended more than
  7, 30 or 90 days ago with their videos and work folders, after saying what will go.
- `voxa clean [folder] [--older-than DAYS]` lists the `<video>_work` folders the command line
  left (only those with Voxa's `state.json` in them) and their size; `--yes` deletes them.
- Settings → Performance sets the largest video the console takes (20 GB unless changed).
- **Every run writes `<video>_work/metrics.json`**, a failed one too: how long each of the
  seven steps took (those taken from an earlier run or a given file marked `skipped`), the
  total against the video's length, peak memory and, on CUDA, peak GPU memory, the device and
  the threads.
- **`--offline`** uses nothing over the internet: Ollama or a `--translation` file to
  translate, a local voice, models already on the computer. A run that would need the internet
  (Google, an API, Edge, OpenAI or Gemini speech, a video from a link, a model not fetched yet)
  stops before it starts and says what to use instead, and Hugging Face and the update check
  stay offline. The Studio has an **Offline** switch (Ollama translates, Piper speaks), and says
  what's missing when Ollama isn't running or Piper isn't installed.
- **The Studio checks Google and Edge before a dub.** They are free but unofficial, so when
  one of them is chosen it is tried in the dub's language (a sentence translated, a sentence
  said), and the Studio warns when it doesn't answer, or when Google is turning the network
  away, instead of the dub stopping halfway. The answer holds for five minutes.
- **A dub takes its share of the CPU.** Its models use the cores divided among the dubs the
  console runs at once, where before each took them all and they fought over them;
  `--threads N` sets the number, and an `OMP_NUM_THREADS` you set is kept. `voxa doctor`
  shows it.

### Changed

- **An uploaded video is on the disk once.** It used to stay in `.voxa_serve/uploads/` and be
  copied into the dub's work folder; it is moved there now, and uploads an older Voxa left are
  cleared at start. An upload too big for the limit, or for the disk with room to dub it, is
  turned away before any of it is read.
- The install hints for XTTS, Anthropic and faster-whisper named `voxa[...]`, an unrelated
  package on PyPI; they name `voxa-dub[...]` now, as does `requirements.txt`.
  `scripts/check_docs.py`, run in CI, finds such a name, or a link to a missing file, in what
  the repository ships.
- Removing a dub with its files also removes its video's work folder (the video, the audio and
  every clip), once no other dub on the list uses it; it used to stay for good.
- **The console transcribes with Whisper turbo, as the CLI always has, instead of base.** On
  150 Azerbaijani sentences base got 76% of the words wrong, small 49% and turbo 22%, and on a
  laptop CPU turbo took only 6% longer than small. Settings → Translation has a "Whisper model" row for a
  quicker one; `voxa.DEFAULT_WHISPER_MODEL` is the one place the default is set.
- **The quality gate listens with base for the languages Whisper hears well and with small
  for the rest** (`--gate-model auto`, the new default, was `tiny`). On four Azerbaijani lines
  said right, base flagged two and small none. A dry run names the model it chose.
- A run without `--target_lang` says it dubs into Russian, the default it has always had; a
  later release will ask for the language.
- **Google translates in blocks, from the video's language.** Up to 4,500 characters of
  consecutive lines go in one request, so Google reads each line next to its neighbours and is
  asked about twenty times less often; a block that doesn't come back line for line is asked
  line by line. It is told the language `--source-lang` names or transcription heard (kept in
  the work directory, so a resumed run knows it too) instead of guessing it per line, and so
  is Ollama.
- A translator that fails is asked again after a growing wait (1 s, then 2 s), and once
  Google turns the network away it isn't asked again: the lines go to the fallback translator
  at once.
- **With `--translator ollama`, a line too long for its time is said in fewer words**, as it is
  with the LLM translators, so a fully local dub keeps its sync too.

## [2.3.0] - 2026-12-18

### Added

- `--tts gemini` speaks with Google's Gemini TTS (`gemini-3.8-flash-tts` by default,
  `--gemini-tts-model` for another) in over 100 languages. `--gemini-voice` picks one of its 30
  voices (default `Charon`), each of which speaks every language; `voxa voices --engine gemini`
  lists them. The key is read from `GEMINI_API_KEY` (or `GOOGLE_API_KEY`), never from the
  command line. When the API is busy Voxa waits as long as it asks and tries again, so a
  free-tier key's few requests a minute slow a dub down rather than stop it. `voxa doctor`
  shows whether the key is set, and a dry run names the model and voice.
- Gemini in the console: the Studio offers its model and its 30 voices, each with the
  character Google gives it, and won't start a dub until its key is there; Settings → Speech
  keeps the key (in Voxa's `.env`, masked) and tests it with Google; the Voices page lists
  them, and a dub's lines can be voiced again in another one, or one per speaker.
- `scripts/make_demo.py` makes Voxa's demo clip from scratch: our own script, slides drawn in
  code and a synthetic narrator (Gemini TTS, or Edge with `--narrator edge`), plus a
  hand-made translation per language on the clip's timings. Nothing in it is filmed or
  borrowed.
- `scripts/benchmark.py --translations DIR` voices the translations in `DIR` instead of
  translating, so the speech benchmark runs without a translation service.
- `docs/audit/`: an audit of the whole project, each finding with the file and line it rests
  on, and a roadmap with acceptance criteria.

### Changed

- The demo at `web/public/demo/` is now that clip, narrated by Gemini 3.8 Flash TTS, and its
  Azerbaijani, Turkish and French dubs, made by Voxa in the same Gemini voice. The earlier demo
  came from a third-party video; it is gone from the repository and its history. Rewriting the
  history changed every commit since July 2026, so a clone made before 2026-12-17 has to be
  cloned again; the tags kept their names.
- `docs/BENCHMARK.md` is measured again on the new clip, with a `base` and a `large-v3` gate
  side by side: Azerbaijani scores 0.56 with the first and 0.14 with the second, on the same
  audio.

## [2.2.0] - 2026-12-12

### Added

- **GigaAM transcribes the 21 languages it knows, Azerbaijani among them, far more accurately
  than Whisper.** `voxa engines install gigaam` installs Sber's GigaAM-Multilingual-v2 (MIT) in
  an environment of its own, and `--whisper-backend gigaam` transcribes with it. On 150
  Azerbaijani test sentences from FLEURS it got 6.7% of the words wrong, where Whisper large-v3
  got 21.1%, turbo 21.6% and base 76.4%, and on a laptop CPU it took 0.15 s per second of speech
  where large-v3 took 1.2 s. Its punctuation and word timings make the lines, as Whisper's do. A
  video in a language it doesn't know, Turkish or Arabic among them, is transcribed by Whisper.
  In the Studio, More › Transcription offers it once it is installed under Engines, and More ›
  Video language says which language the video is in. Settings › Translation › Default
  transcription makes it every new dub's choice.
- **`--source-lang` says which language the video is in.** Whisper guesses it otherwise, and
  its base model took Azerbaijani for Turkish in 40% of the test sentences. With GigaAM the
  language decides which engine transcribes. Without it, Whisper's guess does: from three
  stretches of the audio rather than the first 30 seconds alone, before its noise is reduced
  (which made base hear a 91-second Azerbaijani clip as Turkish), and Turkish with at least a
  20% chance of being Azerbaijani counts as Azerbaijani; Turkish speech gets 0% from every
  Whisper model.

### Changed

- **The README looks like the website.** voxa.servoogle.com has a new design, and the README in
  English, Azerbaijani and Turkish now opens with the same banner. The drift measurement is a
  picture, the four rules that place a line are a table, and the New dub, Voices and Engines
  pages sit side by side. Each picture is in its README's language.

## [2.1.2] - 2026-11-24

### Fixed

- **Chatterbox and VoxCPM2 couldn't be installed on newer NVIDIA drivers, and an engine could
  install a PyTorch its GPU can't run.** Engines were installed with uv's `--torch-backend
  auto`, which takes the newest CUDA build the driver runs. Chatterbox pins PyTorch 2.6, which
  has no CUDA 12.8 or 13.0 build, and VoxCPM2's packages resolve for CUDA 12.6 and 13.0 only,
  so with a driver for CUDA 12.8 or newer their install stopped with "No solution found". And
  Demucs on a GTX 1080 with such a driver got PyTorch 2.11 for CUDA 12.8, which has no kernels
  for Pascal cards. The install now picks the build itself: from the GPU and its driver
  (`nvidia-smi`), the PyTorch uv resolves the engine's packages to for each CUDA build, and
  which GPUs that PyTorch runs on; then it computes on the GPU, and installs the CPU build if
  that fails. Chatterbox gets CUDA 12.6 on an RTX 4090 with a CUDA 13 driver, and the CPU on an
  RTX 50 card, which its PyTorch 2.6 can't run. The engine's card says where it runs.

- **After an update, Voxa Studio could keep running the console it had before.** The server
  sent the console's pages without Cache-Control, so the window kept them for a tenth of their
  files' age, hours for an install a few days old; 2.1.1's language fix ran as 2.0.0's code
  that way. Pages are now checked each time they open, and only the files named by their
  content are kept.
- **A failed engine install said "the lines above say why", with no lines above.** The install's
  output was shown only while it ran. The message now carries uv's own error and what its exit
  code means (2 is a download that failed, 1 packages that can't be installed together), the
  output stays on the card, and it goes into studio.log too.
- **The fallback translator didn't back up Google.** It only took over from an LLM translator,
  though the error a failed translation stops with told everyone to set it. It now takes the
  lines Google (or Ollama) gives back untranslated. When Google turns a network away (it sends
  every request to its captcha page, from the first one), the run says so and what to do.

## [2.1.1] - 2026-11-24

### Fixed

- **Voxa Studio forgot the language you picked.** Pick Azerbaijani on a Turkish Windows, close
  the window, open it again, and it was Turkish: the choice was kept in a session cookie
  (next-intl 4's default), which the window drops when it closes, so the console fell back to
  the system's language. The cookie now lasts a year, in the Studio and in a browser.

## [2.1.0] - 2026-11-23

Dubs that keep the speaker's pace. A line too long for its time is no longer played up to 2.5
times faster and then cut: it is said at its own pace or a little faster, said in fewer words
when an LLM translator is there, and never cut. Every line is checked before it goes in, and
the original's voice is never under the dub. VoxaSetup.exe can now be downloaded from the
website.

### Added

- **VoxaSetup.exe from the website.** voxa.servoogle.com leads with *Download for Windows*, and
  its Installation section starts with the installer: what it does, its size (11 MB, then
  about 1 GB as it installs), and what to do when Windows warns that it isn't signed. Both
  buttons go to `voxa.servoogle.com/download` (also `/VoxaSetup.exe`), which redirects to
  the newest release's VoxaSetup.exe. The one-line installers follow, for every system.

### Changed

- **How a line is fitted into its time.** A line that is too long for the time it has is now
  played at most 1.25 times faster, where it used to be up to 2.5 times; it may start the next
  line up to 0.4 s late, which the next pause takes back; and with an LLM translator it is
  said again in fewer words and voiced again, the shorter wording going into the translation
  and the subtitles too. Nothing spoken is cut off any more: before, whatever didn't fit at
  2.5x was trimmed at the next line's start. In a real Turkish dub with Chatterbox, one line
  was played 2.5x faster and then cut by 724 ms, and Whisper heard a different word in what was
  left. What still doesn't fit plays in full and starts the following lines late until a pause,
  and the log names the line. The LLM translator's character budget is now the time up to the
  next line, not only the time the speaker took. `--no-stretch` now means a line is never
  played faster and runs on instead. Work folders voice their lines again once, since the
  clips they hold were made for the old placement.
- **The original's sound is never under the dub.** Without `--separate` the whole original used
  to play at 5% under the dub, and wherever the dub paused, its speech could be heard alone
  (measured in a real dub: 4.5 s of the original's voice, 32 dB down, while a short line left
  its time free). Now the dub is the only sound, and `--background-volume` applies only to the
  separated background. With `--separate`, where Demucs left some of the voice in the
  background, the background is muted while the original speaks.

- **The README, rewritten in English, Azerbaijani and Turkish.** It is about a quarter of its
  old length and starts where most people do: VoxaSetup.exe and Voxa Studio, then the command
  line. It now says what leaves your computer and what doesn't, and lists what is known not to
  work yet. The details moved to two new pages, [docs/INSTALL.md](docs/INSTALL.md) and
  [docs/USAGE.md](docs/USAGE.md). Out-of-date claims are gone: four speech engines (there are
  six), per-speaker voices for XTTS "considered" (it clones each speaker), prices in a table in
  `voxa.py` (it's `--llm-prices`), subtitles next to the dub (they are in its work folder).
- **The demo GIF and the demo clips left the README.** They were made from someone else's
  video. The pictures are now Voxa Studio, from Voxa's own demo video.
- **docs/RELEASING.md** describes the release as it runs (PyPI, the container image,
  VoxaSetup.exe); it still said Voxa wasn't on PyPI. ARCHITECTURE.md, CONTRIBUTING.md and
  web/README.md cover the server, the Studio window, engines in their own environments and the
  console's checks. `voxa doctor`'s GPU hint links to the GPU section of INSTALL.md.

### Fixed

- **A line could be left out of a dub that was reported finished.** When an engine failed on a
  line, or gave back a silent clip, the line was skipped and the dub completed with a gap there
  (and, before the change above, the original's voice in it). Every clip is now checked: it must
  have sound, and enough of it for its words. A clip that fails is voiced again, up to three
  times, and a line that still fails stops the run with the line named; the lines that worked
  are kept, so running again voices only that one.
- **What Chatterbox says after a line was played as part of it.** Chatterbox often keeps going
  after a pause: in a real dub, 1.5 to 2.9 s of murmur after lines of 1 to 2 s. It wasn't cut,
  because the check only looked for extra *words*, and it only ran with faster-whisper, which
  VoxaSetup doesn't install. So the line counted as twice its length and was played twice as
  fast. Whisper now finds where the line's last word ends and the clip is cut in the pause
  after it, with openai-whisper when faster-whisper isn't there, for VoxCPM2 and XTTS as well.
- **Chatterbox couldn't say a line of five tokens or fewer** ("3.", "Evet."): it raised
  `IndexError: max(): Expected reduction dim 1 to have non-zero size` on every one. Voxa's worker
  now steps around that check in Chatterbox 0.1.7.
- **The engines' own silence counted as speech.** The silence an engine leaves before and after
  a line was part of its length, so a short line was sped up to make room for its own silence.
  It is taken off before the line is placed.
- **A dub without a bed could clip.** A video with no sound of its own got the dub at 1.5 times
  its normalized level, up to +2 dBTP; it now gets the same level as a dub over a background.
- **Changing the language or voice of a Chatterbox or VoxCPM2 dub reused the old clips.** The
  clips those two engines make weren't cleared when a run's speech settings changed.
- **The website's brief for AI search engines (`/llms.txt`) said `pip install "voxa"`.** There
  is no such package on PyPI; Voxa's is `voxa-dub`. It now lists VoxaSetup.exe, the one-line
  installers and `pipx install "voxa-dub[serve]"`. The site's structured data said version
  1.0.0; it gives the download link instead.
- **A long command could only be scrolled with a mouse.** A command block (the website's
  install lines on a phone, the update command in Settings › About) now takes the keyboard's
  focus, so the arrow keys scroll it.

## [2.0.0] - 2026-11-21

The console and Voxa Studio, redesigned as a desktop app: the Studio, the Dubs library, a
dub's lines anchored to its video, Settings in sections, System, notes and a taskbar button
that follow your dubs. The new major number is for that: what you see, and where it is, has
changed. What you run and what you keep has not. The `voxa` command and its options, the
server's API (it only gained routes), your settings, keys, voices and dubs work as before,
and the console's addresses are the same.

### Added

- **Voxa Studio's window looks and behaves like one piece.**
  - **Title bar.** It is drawn in the console's colors on Windows 11 and follows its theme, also
    when Windows' own theme changes. The frame stays Windows' own, so Snap Layouts, resizing by
    the edges and display scaling keep working; a window without a frame, drawn by the page,
    loses those in pywebview.
  - **Size and place.** The window opens where it was closed and at that size, maximized if it
    was. If that monitor is gone, it opens centered.
  - **Starting page.** It is in the theme the console was last in, so nothing flashes. After ten
    seconds it explains the wait (Voxa loading its libraries; measured 9 s warm and 21 s right
    after a restart). If the server doesn't start, a button opens the log folder.
  - **Without Microsoft Edge WebView2** (or with a .NET Framework older than 4.6.2), pywebview
    fell back to Internet Explorer's engine and the window stayed blank. Now a message says so,
    links to WebView2, and the console opens in the browser.
  - **Right-click menu.** WebView2's own is off in the window, so text fields had none. The
    console now offers Cut, Copy, Paste and Select all on a field or on selected text. Reading
    the clipboard for Paste is allowed for Voxa's own local server only, so WebView2 doesn't ask
    about it each time.
- **The console's frame for the desktop app:**
  - **Sidebar.** It collapses to a rail of icons (Ctrl+B) and stays as it was left, with no
    flicker on load. Below 1100 px it is a rail unless opened, and on a phone it moves into a
    menu. It shows how many dubs are going, and a dot when one waits for review.
  - **Header.** It names the page, or *Dubs › the file* on a dub's page.
  - **Status bar.** It shows whether the server answers, where the models run, the dubs running,
    queued or waiting for review, a newer Voxa and how to get it, and which Voxa this is, with
    links to its documentation.
  - **Command palette (Ctrl+K).** Every page, the theme, the language, the sidebar, the
    shortcuts, the last eight dubs and the documentation, by typing a few letters.
  - **Shortcuts.** `?` lists the shortcuts. In Voxa Studio's window Ctrl+N and Ctrl+1…4 work
    too; a browser keeps those for itself.
  - **System theme.** Settings offers it beside Dark and Light.
- **The Studio: a dub put together top to bottom.** It replaces the one long form of New job.
  - **Source and target.** The videos come first, each with its length read in the page. Then
    the target: one or **several languages at once**, a dub each from a single upload. The
    second language reuses the first one's transcription.
  - **Engines as cards.** Translators and speech engines are cards that tell themselves apart:
    offline, needs a key (or has one), clones a voice. An engine that isn't installed can't be
    chosen and links to Engines. A translator without its key holds the dub back, and says to
    add the key in Settings.
  - **Voices.** A voice per language, found by typing and heard before it's chosen.
  - **More.** The rest (Whisper, speakers, background, subtitles in the video, review) sits
    under More, summed up in a line while it is closed.
  - **Summary.** Beside it, the dub's sources, languages and engines, and its seven steps as
    they will run: speaking and assembling skipped for subtitles only, a stop after translating
    for review.
  - **Keys and memory.** Ctrl+Enter starts it, Ctrl+O chooses videos. The choices stay when
    you leave the page and come back, and the last five dubs are listed under it.
- **Stop a dub.** A queued or running dub can be stopped from its page. Its voxa process ends
  with everything it started (ffmpeg, an engine's worker): `taskkill /T` on Windows, the tree
  `ps` lists elsewhere. It shows as stopped, not failed. What it finished stays, so dubbing the
  same video again picks up from there. Through the API: `POST /api/jobs/{id}/cancel`. The
  server shutting down doesn't count as a stop: the next start shows such a dub interrupted, as
  before.
- **Remove a dub from the list**, with its video and subtitles if you tick the box (unticked by
  default). Files that another dub on the list made too are kept. So is the video's work dir,
  whose transcription the video's other dubs reuse. Through the API:
  `DELETE /api/jobs/{id}?files=true|false`.
- **When and where in the queue.** A dub now says when it was made, when its run started and
  ended, and, while queued, how many are before it. In the API these are `createdAt`,
  `startedAt`, `finishedAt`, `queuePosition` and `cancelled`, kept in its history record.
- **A dub's page, redone.**
  - **While it runs:** its seven steps along a line (done, going, waiting for review, failed or
    stopped), the step and time so far, and the log.
  - **The log:** each line's time apart from what it says, warnings and errors in colour and
    findable on their own, following the end unless you scroll up to read, and copied whole with
    one click.
  - **When it's done:** the result (player, files to save, the settings it ran with and how
    long it took), its lines and its log as tabs.
  - **When it fails:** the reason first, and a way to start another dub with the same settings
    in the Studio.
- **A dub's lines, anchored to its video.**
  - **Layout.** The lines sit beside the video, with a timeline over both. Playing marks the
    line being spoken and keeps it in view. A line's time, or its block on the timeline, takes
    the video there, and ▶ (Alt+P) plays just that line and stops at its end.
  - **Original and dub.** The dub and the original switch at the same moment (Alt+O). Before a
    dub is voiced, the original plays with the lines as they read now as its subtitles, edits
    and all.
  - **Each line** shows how its length sits in its time: under the budget, over it (spoken
    faster) or silent. Speakers are told apart by colour and by number.
  - **Finding lines.** Lines are filtered (too long, changed, empty, one speaker's) and
    searched.
  - **Keys:** Alt+↑/↓ moves between them, Ctrl+S saves, Ctrl+Enter voices. Changes not saved
    are counted and can be undone.
  - **Leaving.** Leaving the page with changes not saved asks first.
  - **Long dubs.** Only the lines in view are drawn: 400 lines scroll to the end in about 70 ms.
    This uses @tanstack/react-virtual 3.14.25, MIT, pinned.
- **The original video for the console:** `GET /api/jobs/{id}/source`, served inline with
  ranges so the player can seek, and `hasSource` in a job's summary. For a dub from a link,
  it is the video yt-dlp fetched, told apart from what Voxa made.

- **The Dubs page, a library of every dub.**
  - **Groups.** Dubs going and queued come first, then today's, then earlier ones, each with
    its state as an icon and a word, its file, language and engine.
  - **What each row says.** A running dub's step, a queued one's place, how long a finished one
    took, a failure's reason.
  - **Finding a dub.** Search by file name (`/` goes there) and filters by state and language.
  - **Row actions.** Each row does what its dub needs next: stop it, cancel it if it is still
    queued, check its translation, show its file. Everything else is in its ⋯ menu or on a
    right click: open, show in folder, save the video, use its settings in the Studio, remove.
  - **Keys.** ↑/↓ move along the rows; Delete removes a dub, after asking.
  - **Removing.** The question names the file. It offers to delete the files only when there
    are some. A note then says what happened, including when files were kept because another
    dub made the same ones.
  - **Many dubs.** Measured with 400: drawn in about 0.6 s, and a dub's progress updates only
    its own row.
- **Show in folder.** On a dub's row, its page and its files, Voxa opens File Explorer with the
  dub selected (a failed dub: the folder it worked in). On macOS it uses Finder's `open -R`; on
  Linux, the folder.
  - **Where it works.** The server shows only files in the dub's own folder, and the console
    names which, never a path. It works only for a console on the computer Voxa runs on: in a
    container, or for a console elsewhere, the button isn't there.
  - **In front.** Voxa Studio's window lets Explorer's window come in front of it, which
    Windows allows only if the window in front permits it.
  - **API:** `POST /api/jobs/{id}/reveal?file=video|srt|folder`, and `canReveal` in
    `/api/health`.

- **System: what this Voxa can do, and how to fix what it can't.** A page with `voxa doctor`'s
  checks: FFmpeg, the GPU, each translator and voice, the extras, disk space and updates.
  - **Each check:** what it found, and the fix in this install's own commands, copied with
    one click.
  - **Fixes in the console:** where the console fixes something itself, the check leads there
    instead (a key to Settings, an engine to Engines).
  - **The online services** (Google, Edge, Hugging Face) are tried when asked for. The deep
    checks, which load models, stay in the command line.
  - **Where it opens from:** Settings › About, the status bar's About and the command palette.
  - **API:** `GET /api/doctor?online=`.
- **Settings in seven sections:** General, Translation, Speech, Speakers, Performance, About
  and Reset, with a search over every setting's name and description.
  - **Finding a setting:** a result opens its section, then lights and focuses the setting.
  - **Saving:** changes made anywhere are counted in one bar and saved together (Ctrl+S) or
    discarded. A section with changes not saved has a dot.
  - **Leaving:** a link away, or another language, asks first. The section is in the address
    (`?section=`), so other pages link to one.
  - **Keys:** each is saved on its own and shown only masked, with where it comes from: the
    `.env` Settings writes, or the environment Voxa was started in. Removing one asks first,
    and for one set in the environment says it is back at the next start.
  - **About** has the version and whether a newer one is out, the window's own versions, the
    log folder and the licences.
- **The Hugging Face token pyannote needs (Settings › Speakers).** It is kept like the API keys,
  with the steps to get one: both models' terms, then a token that can read. Its test asks
  Hugging Face whose token it is, and whether each of the two models can be downloaded with
  it.
  - **Through the API:** `PUT`/`DELETE /api/keys/hf` and `POST /api/providers/hf/test`.
  - **Key sources:** `GET /api/keys` adds the token and says where every key comes from.
- **Engines, with what each licence allows first.** Chatterbox, Demucs and VoxCPM2 each show
  their licence and whether commercial use is allowed, with credit, not allowed or unclear,
  by icon and word.
  - **Installing:** the button says the download size, and the install's log follows its
    newest line.
  - **Asking first:** removing an engine, or installing one for non-commercial use only,
    asks in a dialog.
  - **Engines built in:** each carries what `voxa doctor` says about it here: running or
    not, a key missing (with the way to Settings), not installed (with the command).
- **Voices in two tabs.**
  - **The catalogue:** a language found by typing, Edge, Piper or OpenAI, and the voices to
    hear. "Use in the Studio" opens the Studio with that language, engine and voice.
  - **My voices:** clips to clone from, added by dropping a file (named after it until named
    otherwise), heard, and deleted after asking. The Studio links straight to it
    (`?tab=mine`).

- **Voxa Studio's taskbar button follows your dubs.** It shows the running dub's step as a
  progress bar, and something moving while dubs only wait in the queue. When a dub finishes,
  fails, or stops to have its lines checked while the window is behind others, the button
  flashes until you bring the window back. The window watches the dubs itself, so a browser is
  untouched.
- **Notes when a dub needs you.** In the console, a note in the corner says that a dub is done,
  waiting for its translation to be checked, or has failed, each with the way to it. A failure
  stays until you close it. A dub you are looking at isn't announced on its own page.
- **A welcome the first time.** It has three steps, each skippable: a language and a theme;
  what this computer can do (FFmpeg, the GPU, Edge); and the way to a first dub, a 20-second
  preview. Settings › About shows it again.
- **Try again.** A dub that failed, was stopped, or was cut short by Voxa closing runs again
  from its page or its row in Dubs. It is the same dub, picking up where its last run stopped.
  Through the API: `POST /api/jobs/{id}/retry`.
- **VoxaSetup.exe:**
  - **Its own pictures:** a panel with Voxa's mark on the welcome and finish pages, and the
    mark in the header. `scripts/make_installer_art.py` draws them.
  - **WebView2:** Setup checks for Microsoft Edge WebView2, as Microsoft advises. Without it,
    Setup says that Voxa installs anyway and opens its console in the browser.
- **The console in a browser, in CI.** A new job runs the console against the real
  `voxa serve`, with only the dubbing pipeline faked (`tests/e2e/fake_voxa.py`):
  - a 20 s preview made from the Studio's form, stopped for review;
  - a line changed and saved with Ctrl+S, then voiced, then the whole video dubbed;
  - a dub that fails says why, and Try again runs it again;
  - the Settings search opens the setting it finds;
  - axe-core checks every page in both themes against WCAG 2.2 AA and its best practices.

  To run it locally: build the console and install Playwright, then
  `VOXA_E2E=1 pytest tests/test_e2e.py`.
- **A check that the three languages agree** (`npm run check:messages`, run by CI). It checks
  that en, az and tr have:
  - the same keys and the same arguments (`{name}`, plurals);
  - no empty text, and no key given twice;
  - no app text left in English in Azerbaijani or Turkish.

### Changed

- **The console's sections are now Studio, Dubs, Voices, Engines and Settings** (they were New
  job, Jobs, Voices, Models). Their addresses are unchanged. Language and theme moved from the
  top bar to Settings and the command palette. A dub's page names its file in the header
  instead of repeating it.

- **The console's colors pass WCAG AA in both themes, and a check keeps them there.** The
  faintest text (placeholders, some hints) was 3.9:1 on the dark panels and is now 5.5:1. In the
  light theme, white on the cyan buttons was 4.1:1 and is now 5.9:1. The light theme's colored
  badges (cyan, green, amber, red) were 2.6 to 3.8:1 and the dark theme's red one 4.3:1; all are
  4.5:1 or better now. The dark theme's red delete button was 3.6:1 under its white text and is
  now 4.6:1. The light theme's focus ring was 2.8:1 against white and is now 4.1:1.
  `npm run check:contrast`, run by CI, measures every text color on every surface in both
  themes, and fails under 4.5:1 for text and 3:1 for focus rings and outlines.
- **The groundwork for the desktop redesign** (design tokens and building blocks, nothing moved
  yet):
  - new surfaces, a speaker palette, motion timings and a denser type scale for the app;
  - dialogs, menus, right-click menus, tooltips, tabs, switches, segmented controls and choice
    cards, built on Radix, so focus and the keyboard work in them as in a desktop app;
  - a loading state for buttons;
  - the style guide (`/en/style-guide`), rebuilt into a catalogue of all of them in both themes
    and three languages.

- **A newer Voxa is told about in the status bar, not a banner.**
  - **Once:** a note says so, once per release.
  - **How to update:** the status bar's item and Settings › About say how (the new
    VoxaSetup.exe, or this install's command).
  - **No banner:** the banner across the top of every page is gone.
- **The README's console pictures** show the new Studio in each README's language: a finished
  dub's lines beside its video. They are made from Voxa's own demo video.
- **The console in the package is 2.2 MB smaller** (8.7 MB → 6.5 MB). It no longer carries the
  website's pages: each language's landing page and the style guide. An address like `/az/`
  now opens the console in that language (`/az/app/`).

### Fixed

- **Choosing a language in the Studio made a second dub.** Until one was chosen, the Studio
  showed its default (the first language it lists, Russian) as chosen. A click on another
  language added it to the default, so two dubs started. The first language chosen now takes
  the default's place.
- **A VoxaSetup install was told to use a uv it doesn't have.** `voxa doctor` and the console
  gave `uv tool install …` to add an extra. Setup keeps its own uv in its folder, off PATH, and
  tells it where Voxa lives; that command would have installed a second Voxa, or nothing.
  - **The hints now:** in a Setup install, they run Setup's uv with Setup's settings, in
    PowerShell, and keep to this version.
  - **Upgrades keep extras:** running Setup again, to upgrade, now keeps the extras added
    since; before, it went back to its own two and dropped the rest.
  - **Checked by CI:** it adds an extra with the command Voxa gives, runs Setup again, and
    checks the extra is still there.
- **Engines installed in a VoxaSetup install used the wrong Python.** Voxa didn't find
  Setup's uv, so it installed an engine with venv and pip in Setup's Python 3.12, not the
  Python 3.11 the engine asks for. It now uses Setup's uv.
- **Testing a key no longer holds up the console.** The test waited on the provider's answer
  while the server answered nothing else. It now runs in a thread of its own, as
  `/api/doctor` does.
- **System said "Windows 10" on Windows 11**, as Python before 3.12 does. The build number
  now tells them apart.
- **Settings in Azerbaijani** had English words left in (Cloud engine-lər, rate limit, Timing,
  Presetlər); they are Azerbaijani now. Settings' own Save buttons on each card are gone with
  the cards.
- **The console no longer waits for the server on its first page.** The first time the console
  asked for its options, the server imported pyannote to see whether it was installed. That
  took 10.7 s, and nothing else was answered meanwhile: the health check, settings and updates
  all waited behind it. The options are now worked out in a thread of their own. Measured: the
  other answers now come in 4 ms.
- **Dates in the Azerbaijani console.** The browser has no Azerbaijani month names and wrote
  "2026 M11 16". The console now writes "16 noy 2026" itself where the browser can't, on a
  dub's page and in the list.
- **A progress bar no longer turns a dub's log into one long line.** A Whisper model
  downloading, or Demucs, redraws its bar with carriage returns. The log got every state of it
  run together, and colour codes with it. Now each bar leaves only its last state.
- **Language names in the Azerbaijani console.** The browser has no Azerbaijani names for
  languages and gave codes ("Ru", "Tr"); the console now names its twelve itself in all three.
  A dub's steps in Azerbaijani were partly untranslated ("Denoise") and are now all in
  Azerbaijani.
- **The sidebar never marked the first page (New job, now Studio) as the current one** in the
  console Voxa ships. That console is exported with a slash at the end of each address (`/app/`),
  and the match wanted `/app` exactly.
- **Voxa Studio's first page opens in 0.4 s, not 9 to 10 s.** The Studio offers speakers and
  links only when pyannote and yt-dlp are installed. To find out, the server imported them,
  and pyannote alone took 9 s. Now the server finds them without importing them. A dub still
  checks that they import before it runs.
- **Screen readers in the console** (axe-core, WCAG 2.2 AA):
  - **Names:** the search button and the version in the status bar were announced by names that
    left out what they show. On Voices, the language picker gave its label but not the chosen
    language.
  - **Menus:** while a menu was open (a row's ⋯ menu, a right-click), the rest of the page was
    hidden from screen readers but could still take the focus. Menus no longer hide the page.
  - **Contrast:** a line's end time and its fit meter were under 4.5:1 on the highlighted line.
  - **Headings:** the Voices panel beside a dub's lines skipped a heading level.
  - **The log** scrolled only with a mouse. It now takes the focus and scrolls with the keys.
- **English words left in the Azerbaijani and Turkish console:** "Offline", "Video URL", and
  the labels of the commands to install and run Voxa.

## [1.18.0] - 2026-11-16

### Added

- **Apple Silicon's GPU, experimentally (`--device mps`).** `--device auto|cpu|cuda|mps` says
  where Whisper, diarization and the local models run; `auto`, the default, is as before (an
  NVIDIA GPU when there is one, else the CPU), and `cpu` now keeps everything there. `mps` tries
  the Mac's GPU for Whisper, pyannote, Chatterbox and Demucs, each falling back to the CPU if it
  fails there; XTTS, VoxCPM2 and faster-whisper stay on the CPU. Whisper's sparse
  `alignment_heads`, which MPS can't hold (pytorch/pytorch#141711), stays on the CPU while the
  rest of the model moves, so word timing still works. The GPU counts only if a tensor can be
  put on it: GitHub's macOS runners report one that can't. Not measured on a Mac yet, so it is
  off by default; `voxa doctor` says when it's there, and the console's Settings → Advanced
  offers it.

### Fixed

- **A dub spoken in English when Edge's list of voices didn't come.** Microsoft's list now and
  then answers 503 for a moment, and Voxa then spoke the dub with `en-US-ChristopherNeural`:
  Turkish, or any language, read by an English voice, and the run still ended "done", the
  reason printed but not in the log. The list is now asked up to three times. If it still
  doesn't come, a dub into a language other than English stops and says why (running it again
  keeps what's done, and `--edge-voice` needs no list); an English one speaks with that voice
  as before. A language Edge has no voice for is said in the log too.
- **`--diarize` works on real videos.** Voxa reads audio with soundfile in place of
  `torchaudio.load` (for XTTS), but read the whole file each time it was asked for a window of
  it, which is how pyannote reads: diarizing anything longer than about ten seconds failed
  ("Sizes of tensors must match"), whatever the engine. It now reads the window asked for.
  Checked on a two-speaker dialogue: each of its six lines went to the right speaker, and each
  spoke with the voice the console was given for them.
- **The console names a line's speaker as its voices do.** The review editor's voices said
  "Speaker 1" and "Speaker 2", its lines pyannote's `SPEAKER_01` and `SPEAKER_00`, whose numbers
  needn't follow the order they speak in. The lines now say "Speaker 1" too (the id is in the
  tooltip).

## [1.17.0] - 2026-11-16

### Added

- **Subtitles to read, and in the video.** The subtitles a run gives are now cut to read on
  screen: a line spoken can run ten seconds, so each becomes captions of at most two lines of
  about 42 characters (half that for scripts written without spaces), at clause ends where it
  can, each up for its share of the line's time (`<video>_work/captions_<lang>.srt`; the speech
  is still made from one cue per line). `--subtitles-in-video soft|hard` puts them in the
  output video: a track players can turn on, copied in a moment, or drawn onto the picture for
  players and sites that show no tracks, which encodes the video again. With `--subtitles-only`
  they go in the original video, with its own sound (`<video>_subtitled_<lang>.mp4`). The
  console offers both: *Make* a dubbed video or subtitles only (no speech engine needed), and
  where the subtitles go; its player shows them, and a subtitles job's lines can be checked
  and changed like a dub's. `--review` now stops before the subtitles are made.
- **Choose the voices, and keep your own to clone.** `voxa voices --lang az` lists the
  voices to choose from: Edge's (Microsoft's list) and Piper's (the language's voice, and the
  models in ~/.piper_models). `--edge-voice NAME` speaks with one of Edge's instead of the one
  Voxa picks, and a name Edge doesn't have is refused with where to find them. The console
  has a *Voices* page: a language's voices, Edge's and Piper's to hear first, and a library of
  your own clips (any audio or video, kept as 3 to 30 seconds of mono WAV) to clone voices
  from. A new job takes its voice from there: an Edge voice, or for XTTS, Chatterbox and
  VoxCPM2 a library clip (the field took a file path before). A job being reviewed, or done,
  can change its voice and, with speakers detected, give each speaker one, heard saying their
  first line; voicing it again keeps its lines (PUT /api/jobs/{id}/voices, GET /api/voices,
  /api/voices/library, POST /api/voices/listen).
- **A preview: hear the first 20 seconds before dubbing it all.** `--preview [SECONDS]` (20 by
  default, 5 to 120) dubs only the start of a video: the start is copied, not re-encoded, into
  `<video>.preview20s<ext>`, which has a work dir, a log and an output of its own
  (`<video>.preview20s_dubbed_<lang>.mp4`) and is kept, so trying other voices on it reuses its
  transcription. Given subtitles and lines are cut to it. In the console, *Preview the first
  20 s* does the same; its job is marked a preview, and *Dub the whole video* starts a job for
  all of it with the same settings (POST /api/jobs/{id}/full). A preview's and the whole
  video's results sit in one work dir, and each job finds its own.
- **Check the translation before it's voiced, and change it after.** `--review` stops once the
  lines are translated, with nothing voiced, so they can be checked and changed (in
  `<video>_work/translated.json`); running again without it voices them. `--translation FILE`
  voices given lines instead of translating: an .srt, or JSON the way translated.json holds
  them. In the console, *Review* on a new job does the same: the job waits in a new "review"
  status, its lines shown each under the line it came from, with about how many characters fit
  its time, to change and then voice. A finished job's lines can be changed too, and voiced
  again. Each job keeps its own copy of its lines, since dubs of one video to other languages
  share its translated.json; a job waiting for review comes back after a restart.
- **Only the lines that change are voiced again.** A dub records what each line was voiced from
  (`synthesized_lines.json`: its timing, words and speaker). Running it again after some lines
  changed voices just those, and keeps the others' speech, including what the engines reuse
  (Edge's mp3s, the WAVs of Piper, OpenAI, XTTS, Chatterbox and VoxCPM2), which would otherwise
  have kept speaking the old words. A dub made before this release is voiced again whole the
  first time its lines change.
- **Voxa says when a newer version is out.** Once a day the console, `voxa serve` and
  `voxa doctor` ask PyPI for voxa-dub's newest version, a plain request for PyPI's public JSON
  that carries nothing about the machine, its user or their videos, and keep the answer in
  `~/.voxa/update.json` (after a failed attempt, they try again an hour later). When it's newer
  than the one running: a bar in the console with the release notes and the way this install
  gets it (the new VoxaSetup.exe for an install it made; otherwise the one command for a uv
  tool, pipx, pip or git-checkout install, or `docker pull` for the image), a line when
  `voxa serve` starts, and a row in `voxa doctor`. "Not now" hides the bar until the next
  release. The console's sidebar shows the version it runs. Turn it off in Settings → Advanced,
  or everywhere with `VOXA_NO_UPDATE_CHECK=1`. Pre-releases are never offered.

### Fixed

- **Install hints keep the CPU build of PyTorch.** The commands `voxa doctor` suggests for an
  install the one-line installers made (adding an extra, reinstalling, upgrading a dependency)
  now pass `--torch-backend auto`, as the installers do. uv doesn't keep the backend with the
  tool, so the old commands took PyTorch from PyPI alone, which on Linux is the CUDA build
  (about 3 GB) even on a machine without an NVIDIA GPU.

## [1.16.0] - 2026-11-15

### Added

- **VoxaSetup.exe, an installer for Windows.** A wizard for the current user, with no
  administrator rights, attached to each release (and at `releases/latest/download/VoxaSetup.exe`).
  It puts uv, the Python uv downloads and Voxa with its console in one folder
  (`%LOCALAPPDATA%\Programs\Voxa`), installs FFmpeg with winget when it's missing, adds a Voxa
  Studio shortcut to the Start menu (and, by choice, the desktop), and registers itself in
  Apps & features. Uninstalling removes that folder and the shortcuts and keeps the dubs,
  settings and keys in `%USERPROFILE%\Voxa`. It's 12.5 MB: Python and PyTorch (the CUDA build
  when uv finds an NVIDIA GPU) download during setup. English and Turkish; not code-signed
  yet, so SmartScreen may warn. Each release builds it, installs that release from PyPI with
  it on a clean Windows runner, checks it, uninstalls it, and only then attaches it; CI does
  the same with every commit's wheel.

- **Voxa's icon on Voxa Studio, its shortcuts and the site's tabs.** The window, its taskbar
  button and the Windows shortcut showed Python's icon; they now show Voxa's wave mark, the one
  the site and the console already used, drawn for each size from 16 to 256 px, with the bars on
  whole pixels up to 32 px so they stay apart. The Linux launcher has it too. The site's and the
  console's `favicon.ico` was still Next.js's default triangle, which browsers often take over
  the PNG icon; it is Voxa's mark now. `scripts/make_icons.py` draws them all.

## [1.15.0] - 2026-11-15

### Added

- **Voxa Studio opens in a window of its own.** `voxa studio` showed the console in a browser
  tab beside the terminal running its server; with the new `[studio]` extra (pywebview: Edge
  WebView2 on Windows, WebKit on macOS) it opens a window instead, and the `voxa-studio`
  launcher opens no terminal at all. The one-line installer sets this up on Windows and macOS,
  and the Windows shortcut now starts `voxa-studio.exe`. The window shows at once, while the
  server starts (2.1 s against 31.5 s before, on a first launch), and keeps the console's
  language and theme between launches. Closing it stops the server and every process it
  started, a dub's included; a Windows job object does that even if the window crashes, and
  with a dub running it asks first, in English, Azerbaijani or Turkish. A second launch opens a
  window on the server already running. Without the extra, or on Linux without GTK or Qt, it
  opens the browser as before (`--browser` asks for that). The server's output goes to
  `.voxa_serve/studio.log`. Tested live on Windows 11, not yet on a Mac.

- **The console keeps its list of dubs when Voxa Studio is closed.** Jobs lived only in the
  server's memory, so closing it emptied the Jobs page, though the dubs stayed on disk. Each
  job is now also a record in `.voxa_serve/history/`, written when it's created, starts and
  ends, with the last 2,000 lines of its log, and the next start lists them again in the order
  they were made, with their downloads and log. A dub that was still running when the server
  stopped shows as failed and says to dub the same video again, which reuses the steps it had
  finished. Paths are kept relative to the folder, so it can be moved with its jobs. In a live
  test, a server killed mid-dub came back with all four of its jobs: the finished one
  downloadable and its 35 log events replayed, the cut-off one marked as such.

## [1.14.2] - 2026-11-14

### Changed

- **The package states its licence as an SPDX expression** (`License-Expression: MIT`), which
  setuptools will require from February 2027 (until then it warned on every build), and names
  its licence files, `LICENSE` and `NOTICE.md`, rather than taking every `LICENSE*` file it
  finds next to them in a local checkout.

### Fixed

- **`--tts piper` runs the Piper installed with Voxa before one on PATH.** It took whatever
  `piper` came first on PATH, and only then the one `voxa-dub[piper]` installed beside Voxa's
  own Python: another install's, at another version, or on Linux GNOME's mouse settings app,
  which is `/usr/bin/piper` too. `voxa doctor` showed the one it would run, so in a test it
  pointed at a different Python's Piper. On a Python installed for everyone on Windows, it also
  looks in its `Scripts` folder, where pip puts Piper apart from `python.exe`.

## [1.14.1] - 2026-11-09

### Changed

- **The one-line installer lets uv pick the PyTorch build that fits the machine.** On Linux it
  installed PyPI's PyTorch, a CUDA build: of the 3.15 GB it downloaded, 2.5 GB were NVIDIA
  libraries, on machines without an NVIDIA GPU too, where the CPU build comes to 0.66 GB. Now
  it sets `UV_TORCH_BACKEND=auto`, so uv takes the CUDA build matched to the driver when it
  finds an NVIDIA GPU and the CPU one otherwise; on Windows, where PyPI's build is CPU-only, a
  GPU no longer goes unused. Set `UV_TORCH_BACKEND` yourself (`cpu`, `cu128`, …) to choose. Beside
  the CPU build on Linux it also leaves out Triton, 1.04 GB that Whisper only runs on an NVIDIA
  GPU (the Docker image already did), so a Linux install comes to 1.4 GB, where it was 2.3 GB
  with Triton; on Windows without a GPU it installed torch 2.15.0+cpu, 0.85 GB in all.

### Fixed

- **`VOXA_NO_MODIFY_PATH` now keeps uv's own installer off PATH too.** When uv wasn't there
  yet, the one-line installer fetched it with astral's installer, which added `~/.local/bin`
  to PATH regardless; it now passes `UV_NO_MODIFY_PATH=1` along.

- **Intel Macs: installing no longer builds numba from source, and Whisper can read the
  audio.** PyTorch stops at 2.2.2 on an Intel Mac, built against NumPy 1, and pip put NumPy 2
  beside it, so `torch.from_numpy` failed ("Numpy is not available") and every transcription
  with it. And numba 0.63 and llvmlite 0.46 dropped their Intel Mac wheels, so pip set out to
  build them from source, which needs cmake and LLVM. On Intel Macs only, Voxa now asks for
  NumPy below 2 and numba below 0.63, and everything it installs comes as a ready-made wheel;
  nothing changes elsewhere. With those versions on Windows (torch 2.2.2, NumPy 1.26.4, numba
  0.62.1) Whisper heard the clip and a dub came out whole, where NumPy 2.3.5 failed; it hasn't
  been run on an Intel Mac itself.

## [1.14.0] - 2026-11-09

### Added

- **Python 3.13 and 3.14.** CI and the release now test them alongside 3.10–3.12. On both, Voxa
  and its `[serve]` and `[piper]` extras install from ready-made wheels, `voxa serve` runs, and
  a 29-second clip dubbed into German came out whole: Whisper missed at most one word of Edge's,
  and 3–4 of Piper's, a voice that misses 5 of the same clip on 3.11. On an Intel Mac stay on
  3.10–3.12, since PyTorch has no build for 3.13 or later there, and on any Mac, Piper on 3.14
  needs macOS 14 or newer, as far back as onnxruntime builds for it.

### Removed

- **Python 3.9.** It reached its end of life in October 2025, so Voxa now needs 3.10 or newer.
  On 3.9, pip keeps installing 1.13.0, the last release that runs there. The one-line installer
  and the Docker image bring their own Python 3.12, so they aren't affected.

### Security

- **Another site can no longer drive the console from your browser, and the console asks for
  a token when other machines can reach it.** On 1.13.0, a request addressed to another site's
  name, which is what a page that points its own domain at 127.0.0.1 sends, could list the
  keys (masked) and the jobs and change the settings, and another site could upload a file;
  started with `--host 0.0.0.0`, anyone who reached the port could dub with your keys and
  download your dubs. Now `voxa serve` on 127.0.0.1 answers only to `localhost` and
  `127.0.0.1` and refuses changes another site sends, and on any other `--host` (as in Docker)
  it asks for an access token: a new one each start, printed in the link to open, or your own
  from `--token` or `VOXA_TOKEN`. The link leaves the token in an HttpOnly, SameSite=Strict
  cookie and the access log shows it as `[hidden]`. With the token, the console can change
  settings, keys and engines from inside a container too, which it couldn't before.

## [1.13.0] - 2026-11-06

### Added

- **VoxCPM2 (`--tts voxcpm`), cloning in 30 languages.** `voxa engines install voxcpm` puts
  OpenBMB's VoxCPM2 (Apache-2.0, code and weights) in an environment of its own, and `--tts
  voxcpm` clones each speaker from the original video, as Chatterbox does, in 30 languages:
  seven of them (Vietnamese, Thai, Indonesian, Tagalog, Khmer, Lao, Burmese) no other cloning
  engine in Voxa speaks. It is made for an NVIDIA GPU. On a laptop CPU (Ryzen 5 5600H) a
  sentence took 2–3 minutes, 18–22× its length in its own voices and 26–31× cloning, and
  loading it peaked at 9.5 GB of memory (in float32 it doesn't fit 14 GB at all), so the dry
  run says so, and on a CPU the run says how long its speech may take: a 29-second clip dubbed
  into German took 12.5 minutes, 11 of them speaking, where the run had said 8 to 14. In a
  test in five languages (en, de, tr, vi, id) Whisper heard every word it said; its clones of
  an English speaker scored 0.74 for speaker similarity (ECAPA), 0.50 speaking German, against
  0.02–0.17 for its own voices.

### Changed

- **Ollama lets go of its model before Chatterbox or VoxCPM2 loads**, as it already did before
  Demucs: translation is over by then, and llama3's 5 GB plus the 9.5 GB VoxCPM2 peaks at
  while loading come to more than a 14 GB laptop has.

### Fixed

- **The console's voice sample reaches Chatterbox.** The console sent its **Voice sample** to
  XTTS only, so a Chatterbox dub cloned from a sample cut from the video instead of the one
  given. Every cloning engine gets it now.

## [1.12.0] - 2026-11-05

### Added

- **Keep the music and effects (`--separate`).** The original stays under the dub as a faint
  bed, at 5%, which leaves its music barely audible and its speech only quieter. With `voxa
  engines install demucs` and `--separate`, Demucs takes the speech out first, in an
  environment of its own, and the music and effects go under the dub at full volume. In a test
  mix of speech over music, dubbed into German, the music came out 26 dB louder than in the
  faint bed and the original speech 5 dB quieter. The separation runs before transcription, so
  Whisper and a cloned voice get the speech alone: over music 12 dB louder than the speech,
  Whisper's word error rate fell from 32% (it made up the last sentence) to 12%, and in a
  cloning reference cut from it the gaps between words are 30 dB under the voice instead of 3.
  A transcript already made is kept, so adding `--separate` to a finished dub only remixes it.
  Where the dub speaks, the background is lowered just enough to stay 10 dB under it, and
  between lines it plays at its own level (`--no-duck` keeps it at one level): over music 12
  dB louder than the speech, which came out 7 dB over the dub, German Whisper misheard 34% of
  the dub without that and 6.5% with it, the same as under the faint bed (5.2% alone). On a
  laptop CPU it took 0.6× the video's length and 1.7 GB of memory, however long the video,
  since it works two minutes at a time; the result is kept for a dub of the same video into
  another language. Ollama keeps the model it translated with in memory for five minutes,
  which in a batch left Demucs short on a 14 GB laptop, so Voxa asks Ollama to free that model
  first (5.0 GB for llama3). The console offers it as **Background → Keep the music and
  effects**. Demucs' code is MIT, but the licence of its weights is unclear, which `voxa
  engines`, the console and the dry run say.
- **The container image has the console, and engines install into a volume.** `docker run -p
  127.0.0.1:8000:8000 … ghcr.io/akshinmrv/voxa serve --host 0.0.0.0` opens the console on
  http://127.0.0.1:8000; it is built from `web/` in a stage of its own, so the image needs no
  Node. `voxa engines install` works in the container too, into `/engines` (a volume, so an
  engine outlives the container), and the console uses what is there. A port-mapped request
  isn't loopback, so the console can't change settings, keys or engines from inside a
  container; its refusal now says to pass keys with `-e` and install an engine with the CLI.
  CI builds and starts the image on every push, where before only a release built it.
- **Ollama wherever `OLLAMA_HOST` says.** Voxa called Ollama on localhost:11434 only, which
  inside a container is the container itself. It now reads `OLLAMA_HOST` as Ollama's own tools
  do (`host`, `host:port` or a URL), so `-e OLLAMA_HOST=http://host.docker.internal:11434`
  reaches Ollama on the host; `voxa doctor` says where it looked.

### Changed

- **The container image is 1.3 GB smaller.** openai-whisper pulls in triton on Linux for its
  CUDA kernels, which it imports only for a tensor on a GPU; the CPU-only image no longer
  carries it. The same build measured locally with and without it: 4.31 GB → 2.98 GB; a dub
  inside it (Whisper, Ollama on the host, Edge) came out in German, as Whisper heard it back
  (p=1.0).

## [1.11.1] - 2026-11-04

### Security

- **Your OpenAI key is no longer sent to a self-hosted speech server.** With
  `--openai-tts-base-url` set, speech requests carried `OPENAI_API_KEY` to that address — to
  the server you meant, or to whatever else answers there. Such a server now gets no key, or
  `OPENAI_TTS_API_KEY` (`--openai-tts-api-key`) if it wants one of its own; one that refuses a
  request for want of a key is told once which variable to set, and `voxa doctor` says which
  key the server gets. Checked with a local server that records each request's header: 1.11.0
  sent it the OpenAI key; now it receives none, or the server key when one is set.

### Fixed

- **The console's connection test for OpenRouter asked OpenAI.** It sent the OpenRouter key to
  api.openai.com, which refused it, so the test failed whatever the key. It now asks OpenRouter
  — on its key endpoint, since OpenRouter's model list answers any key.
- **Edge speaks again on installs with an older edge-tts.** Microsoft's service now refuses
  (403) every request from edge-tts before 7.3.0, which added the token it asks for, so the
  default engine made no speech at all. Voxa needs edge-tts 7.3.1 or newer — upgrading Voxa
  brings it — and when Microsoft refuses one anyway, the log names the installed version and
  the command that upgrades it. Checked on one machine, minutes apart: 7.2.8 got a 403 every
  time, 7.3.0 and 7.3.1 spoke.
- **A video with no audio track is explained, and can be voiced.** It used to stop at step 1
  on ffmpeg's "Output file does not contain any stream". Now the run, and `--dry-run`, say
  before anything is made that there is no speech to transcribe, and point to `--subtitles`:
  with a script, a silent screen recording is voiced and the dub becomes its only track. A
  cloning engine asks for `--voice-sample` there, since there is no voice to copy.

## [1.11.0] - 2026-11-03

### Added

- **Chatterbox, and engines that install themselves.** `voxa engines install chatterbox` — or
  Install on the console's Models page — puts Chatterbox Multilingual (MIT) in an environment of
  its own under `~/.voxa/engines`, made with uv, which also picks the CPU or CUDA build of
  PyTorch for the machine. Its pinned PyTorch and transformers can't clash with Voxa's or
  XTTS's, and `voxa engines remove` deletes it. `--tts chatterbox` then clones each speaker
  from the original video in 23 languages, through a worker that loads the model once per run.
  As Chatterbox's README advises for cloning across languages, `cfg_weight` is 0 so the dub
  doesn't keep the source language's accent. Measured on a laptop CPU: German, Russian and
  Turkish sentences cloned from an English speaker came back word for word (CER 0), at 40–60
  seconds a sentence; a 45-second clip took 11 minutes to dub, so a GPU matters. Every clip
  carries Resemble AI's inaudible PerTh watermark. `voxa doctor`, `--dry-run` and the job form
  say when it isn't installed or doesn't speak the language, before a run starts.
- **Speech a voice model adds after a line is cut.** Chatterbox sometimes keeps talking once
  a line is over — a few made-up words, or part of the line again. Each clip is transcribed
  with word timings (by the quality gate's ASR, or a small faster-whisper model of its own) to
  find where the line ends, and what follows is cut with a short fade. On the clip where it
  happened, the line's character error went from 19% to 0 with every word kept; the four
  clean clips were left as they were.
- **A one-line installer.** `irm https://voxa.servoogle.com/install.ps1 | iex` on Windows,
  `curl -fsSL https://voxa.servoogle.com/install.sh | sh` on macOS and Linux. It needs no
  Python beforehand: uv installs Voxa and its console into an environment of their own, with
  the Python they run on. It installs FFmpeg through winget or Homebrew (on Linux it prints the
  command, since that needs sudo), adds a Voxa Studio shortcut, and ends with `voxa doctor`.
  The site's install section, which still showed a clone-and-`pip install .` route, now shows
  these instead.
- **`voxa doctor` checks the install.** It lists what works (FFmpeg, packages, GPU, each
  translator and voice engine, the extras, disk space), what is optional and not set up,
  and the command that fixes each item for this install: `pipx inject` when Voxa lives in
  pipx, the running Python's pip otherwise. It says whether an API key is set, never its
  value. `--online` also tries Google, Microsoft Edge and Hugging Face, which is how a
  rate-limited Google endpoint shows up before a dub fails on it; `--deep` loads XTTS and
  pyannote, which break on dependency updates; `--json` is for scripts. When Voxa can't
  start for a missing package or FFmpeg, it now points at `voxa doctor` (the missing-package
  message used to suggest `pip install -r requirements.txt`, which a pip install doesn't have).
- **`voxa studio`: the console now comes with the package.** Installing `voxa-dub[serve]`
  used to bring only the server; the console had to be run from a clone of the repository
  with Node. The package now carries it as a static build, `voxa serve` serves it on the same
  address as its API, and `voxa studio` starts the server and opens the console in the
  browser, in the browser's language. The Docker image doesn't include it yet.
- **Self-hosted speech servers get the target language.** With `--openai-tts-base-url`, each
  request now carries the target language — a field Chatterbox-TTS-Server and VoiceStudio accept
  for choosing it — while OpenAI's own API gets nothing extra. A server that rejects the field
  gets the line again without it and isn't sent it again. `--dry-run` names the server and the
  language instead of reading as if the speech went to OpenAI. Tested end to end with
  VoiceStudio 0.5.7 and its OmniVoice model on a CPU: a 45-second clip dubbed into Azerbaijani,
  each line transcribed back within 7% character error of the text Voxa sent (2.9% on average).
- **NOTICE.md covers self-hosted speech servers** (§4.6): the dub's licence follows the model
  the server runs, not the server. VoiceStudio's default model, OmniVoice, is non-commercial;
  Chatterbox is MIT. The README shows how to point Voxa at VoiceStudio.

### Fixed

- **A translation with letters of another script is caught.** An LLM can slip a word in
  another script into a line — Ollama's llama3 put Chinese characters into a Turkish one —
  and the voice then stumbles over it. Such a line is now translated again, then with
  `--fallback-translator`, and if it's still mixed the foreign letters are dropped; the log
  says which line and what happened. Latin letters always pass, since brand names and
  acronyms keep them in any language. On that Turkish dub, one retry gave a clean line.
- **Piper wasn't found in a pipx install on Windows.** Its binary isn't on PATH there, and
  Voxa looked next to Python for `piper` while the file is `piper.exe`.
- **The install hint for `voxa serve` named the wrong package.** Without the `[serve]` extra
  it told you to install `voxa[serve]`; `voxa` on PyPI is an unrelated project, and the
  package is `voxa-dub`.

## [1.10.0] - 2026-10-27

### Added

- **Piper says what each voice's licence allows.** Every voice in the table now carries the
  licence from its model card, and Voxa reports it when it picks the voice — as a warning when
  the voice isn't cleared for commercial use — and in `--dry-run`. Until now the README called
  `--tts piper` "fully permissive", but several of its voices are licensed for non-commercial
  or research use only, and nothing at run time said so. A network test
  (`VOXA_NETWORK_TESTS=1`) checks each label against the voice's model card.

### Changed

- **Piper's English, Russian and Vietnamese voices are now cleared for commercial use.** English
  moves from `en_US-lessac` (research licence) to `en_US-kristin` (public domain), Russian from
  `ru_RU-ruslan` to `ru_RU-denis` (CC BY-NC-SA 4.0 → CC0), and Vietnamese from
  `vi_VN-vivos-x_low` to `vi_VN-vais1000-medium` (CC BY-NC-SA 4.0 → CC BY 4.0), so 11 of the 15
  voices now allow commercial use, up from 8. Measured by transcribing the same three sentences
  per voice with Whisper large-v3 and no language hint: the Vietnamese character error rate drops
  from 11.2% to 1.3%, Russian is unchanged at 0.9%, and English goes from 0.4% to 0.9%, with
  every English error, old voice and new, on the word "Voxa". The new English voice speaks a
  little slower (17.5 characters a second, against 20.3). It downloads on the first run after the
  update. NOTICE.md now also lists the voice each one was fine-tuned from.

## [1.9.1] - 2026-10-22

### Fixed

- **`voxa serve` on Python 3.9: a queued dub no longer crashes.** A job that had to wait for a
  free slot — a second video while the first was still running — failed with "attached to a
  different loop" instead of starting once the first one finished. Python 3.10 and later, and the
  Docker image, were not affected.

## [1.9.0] - 2026-10-21

### Fixed

- **Piper now speaks the target language — and fetches its own voice.** Every language except
  Russian was being spoken with the English voice (`en_US-lessac`), and the model was never
  downloaded: `--tts piper` only worked if the right file was already in `~/.piper_models`. The
  per-language voice table existed but wasn't used. Voxa now picks the voice from that table and
  downloads it, with its config, from rhasspy/piper-voices on first use; after that the run is
  fully offline. A language with no voice mapped fails with a clear message — and `--dry-run`
  reports it up front — instead of falling back to another language's voice. Two entries pointed
  at voices that don't exist (Japanese, Dutch) and were corrected. Measured on the same German
  sentence: Whisper hears the new voice as German (p=1.00) and transcribes it almost verbatim;
  the old one came out as unintelligible English. Reported by @deelipsolanki-DSML in #6.
- **A translation that didn't happen no longer finishes as a dub.** When the translator failed —
  Google rate-limiting the machine, an unreachable Ollama, a bad key — each engine handed the
  source text back, and that flowed on into synthesis: the run reported success with a "German"
  dub spoken in English, and cached it, so running again changed nothing. Voxa now checks the
  translation before using it. If nothing came back translated, or at least two lines and half of
  them didn't, it stops with a clear error, saves nothing, and the next run retries. A few lines
  left as they were — names, numbers, a lone "OK." — only produce a warning. Found while testing
  the Piper fix above.

### Added

- **Queue several videos in one go.** The job form takes more than one video now: drop or pick
  a handful and each gets its own job, uploaded in order. A single video still opens on its own
  page; a batch goes to the jobs list, where they can be watched together. How many of them
  actually run at the same time is the concurrency setting below.
- **Save each dub automatically (Settings → Advanced).** With it on, a finished job's video is
  downloaded as soon as it completes, instead of waiting for a click. Only dubs that finish
  while the console is open are saved — opening the jobs list doesn't re-download the history —
  and a browser may ask permission before saving several files from one page. Off by default.
- **Dub several videos at once in the operator console.** `voxa serve` ran one job at a time, so
  a second upload just queued. Settings → Advanced now has "Videos dubbed at once" (1–4,
  default 1, so nothing changes unless you ask for it). Raising it pays off when the engines
  spend their time waiting on the network — cloud translation and speech — and costs memory
  when they don't, since each job is a separate process loading its own Whisper model. Two dubs
  of the *same* video still run one after the other: they share a content-keyed work dir and its
  resume state, so overlapping them would race. The limit is read when a job starts, so changing
  it applies to the next job without restarting the server.

## [1.8.0] - 2026-07-30

### Added

- **Dub from a URL in the operator console.** The `voxa serve` job form now has an "Upload
  file / From URL" switch: paste a video link and the backend runs the CLI's URL pipeline
  (yt-dlp download, then the normal dub) instead of an upload. It appears only when the `url`
  extra is installed, and carries the same Terms-of-Service notice as the CLI — you are
  responsible for having the right to the content. This closes the gap where the URL input
  shipped in 1.4.0 for the CLI only.

## [1.7.0] - 2026-07-30

### Added

- **Translation and speech cost estimates.** The per-job summary now reports an estimated cost, not
  just token counts. For translation, a couple of low-cost defaults are built in and `--llm-prices`
  (a JSON object of `model → [input, output]` USD per 1M tokens, usually set once in a `--config`
  file) covers any model on your plan. For OpenAI TTS, the characters spoken are always reported and
  `--tts-price` (USD per 1M characters) turns that into a cost. Free engines and unpriced models
  still just report usage.

### Changed

- **A running clock on a single-video run.** The source media length is logged up front and each
  long step prints the elapsed time — `[6/7] (2m10s) Synthesizing speech...` — so a long dub isn't
  a silent wait. The fine-grained "time remaining" stays on the per-segment progress bars, since
  step cost depends on the engine and hardware.

## [1.6.4] - 2026-07-29

### Fixed

- **A closing line that breathes past the source audio is no longer cut off.** The last-line pacing
  (1.6.1) can extend the final line to the end of the *video*, but the mix ended it at the source
  *audio* stream — which can be shorter than the video — truncating the sentence. The mix now runs
  to the longer of the two, so the closing line always finishes.

### Added

- **Per-speaker voices for XTTS and Piper, plus a `--speaker-voices` override.** Under `--diarize`,
  XTTS now clones each speaker from where they talk in the source, so every dubbed speaker keeps the
  original speaker's voice. `--speaker-voices "SPEAKER_00=voice,SPEAKER_01=voice"` pins a voice per
  speaker for any engine — Edge/OpenAI voice names, Piper model files (the only way to get
  per-speaker Piper, whose pool is one voice per language), or XTTS reference wavs. Unlisted
  speakers keep the automatic voice.

## [1.6.3] - 2026-07-28

### Added

- **The operator console runs diarization.** The `voxa serve` job form now has a "Speakers" toggle
  that gives each speaker their own voice, with an optional speaker count — mirroring the CLI's
  `--diarize`. It appears only when the `diarize` extra is installed, and the Hugging Face token is
  read from the server's environment, just like the OpenAI key.

### Changed

- **Diarization folds a voice it accidentally split.** In auto mode (no `--num-speakers` or
  `--max-speakers`), pyannote can split one clean voice into two speakers; Voxa now merges speakers
  whose voice embeddings are near-identical back into one, so a two-person clip isn't dubbed in
  three voices. It merges by voice, not by timing, so it never mislabels the way a positional guess
  would, and setting a count or bound keeps pyannote's own clustering untouched.

## [1.6.2] - 2026-07-28

### Added

- **`--min-speakers` / `--max-speakers` for `--diarize`.** Bound the speaker count when you don't
  know it exactly — pyannote clusters within the bounds, which curbs the over-splitting a clean or
  short recording can produce. `--num-speakers` still wins when you do know the exact count.

### Changed

- **Diarization is steadier.** Sub-quarter-second diarization turns (a clipped word, a brief
  misattribution to a new speaker) are dropped before speakers are assigned, and a segment that
  overlaps no turn now takes the nearest turn's speaker instead of an arbitrary one.

## [1.6.1] - 2026-07-28

### Changed

- **The final line now finishes at a natural pace.** The last line has nothing after it to overlap,
  so it is no longer compressed to its own spoken window — it plays out to the end of the media
  (its start still anchored to the source), which keeps a wordier final line from sounding rushed.
  Earlier lines already breathe into the pause that follows them, added in 1.6.0.

### Documentation

- The README (all three languages) now documents speaker diarization (`--diarize`) and its
  per-speaker voices, and notes that the most natural pacing comes from an LLM translator.
  `NOTICE.md` records the pyannote diarization model: MIT, gated on Hugging Face, no commercial
  restriction.

## [1.6.0] - 2026-07-28

### Added

- **Speaker diarization with per-speaker voices (`--diarize`).** Detects who speaks when
  (pyannote.audio), keeps every sentence within one speaker, and gives each speaker a **distinct
  voice** — Edge picks different voices from the language's pool, OpenAI cycles its voice set.
  Optional extra (`pip install 'voxa-dub[diarize]'`) with a Hugging-Face-gated model: MIT-licensed
  and free to ship, but you accept its terms and pass a token (`--hf-token` / `HF_TOKEN`). Optional
  `--num-speakers` hint. Default off, so runs without `--diarize` are byte-for-byte unchanged.
  Piper/XTTS stay single-voice for now, and it isn't yet combinable with `--subtitles`
  (diarization needs the source audio).

### Changed

- **Dubbed lines now breathe into the pause before the next line.** When the target language is
  wordier than the source (Turkish or Russian for English, say), a line no longer has to be sped
  up to fit only its original spoken window — it may extend into the following silence, up to a
  short gap before the next line's onset, so the pace stays natural instead of sounding rushed.
  The start of every line is still anchored to the source timeline, so nothing drifts and lines
  never overlap. This pairs with an LLM translator's per-line length budget for the most natural
  result; with the plain `google` translator a very verbose line can still be compressed to fit.

## [1.5.0] - 2026-07-27

### Added

- **Import subtitles with `--subtitles file.srt`.** Skip Whisper and dub from a source-language
  SRT you already have — hand-corrected captions, or accurate subtitles that shipped with the
  source. The lines are still translated and spoken; audio extraction and transcription are
  skipped, and editing the SRT re-runs the stages that depend on it. Local files and the normal
  transcribe-first flow are unchanged.

## [1.4.0] - 2026-07-27

### Added

- **Dub straight from a URL.** `voxa <video-url> --target_lang de` downloads the video with
  yt-dlp and then runs the normal pipeline on it. It is an optional extra —
  `pip install 'voxa-dub[url]'` — because downloading may breach the source platform's Terms
  of Service: the CLI prints a notice and **you are responsible for having the right to the
  content**. Local files behave exactly as before, and `--dry-run` reports the pending
  download without fetching anything.

## [1.3.1] - 2026-07-27

### Added

- **`voxa --version`.** Prints the version and exits.

### Fixed

- The version now comes from the package metadata (a single source of truth built from
  `pyproject.toml`) instead of a hard-coded "v1.0" string, so the `--help` banner, the startup
  configuration box and `--version` all report the real release (e.g. 1.3.0) instead of a stale
  number.

## [1.3.0] - 2026-07-26

### Changed

- **Network TTS now synthesises in parallel.** OpenAI and Edge speech ran one HTTP request
  per segment, sequentially — the single biggest bottleneck on a long dub, and one a GPU
  cannot help because the work is remote. Synthesis and placement are now separated: segments
  are synthesised concurrently (bounded by `--tts-workers`, default 4) while the
  order-dependent anchored placement pass stays sequential, so timing and drift are unchanged.
  On a measured run (2.4-min clip, 37 segments, RTX-class VPS) the speech step dropped from
  57.5s to 18.5s for OpenAI TTS at the default 4 workers (3.1×), and to 12.7s at 8 workers
  (4.5×); Edge TTS went 44.0s → 17.1s (2.6×) → 13.6s (3.2×). Longer, more network-bound clips
  gain more. Offline engines (Piper, XTTS) stay sequential since they are CPU/GPU-bound. Use
  `--tts-workers 1` for the old one-at-a-time behaviour, or raise it if your API tier allows.

### Added

- OpenAI TTS requests now retry with exponential backoff on rate-limit / 5xx errors, so the
  added concurrency rides out a 429 instead of dropping that segment's audio.
- **The operator console exposes the parallel-synthesis worker count.** Settings → Advanced has
  a "Parallel speech requests" field (1–16) that drives `--tts-workers` for console jobs, so the
  concurrency can be raised or lowered without touching the CLI.

## [1.2.0] - 2026-07-26

### Added

- **OpenRouter translator.** `--translator openrouter` reaches OpenRouter's OpenAI-compatible
  gateway, so a single `OPENROUTER_API_KEY` unlocks models from many vendors (DeepSeek,
  Gemini, Llama, and OpenAI/Anthropic too) with no extra to install — the `openai` client is
  already a core dependency. Model names are vendor-prefixed, e.g. `--openrouter_model
  deepseek/deepseek-chat`. It works everywhere the other LLM translators do: as a
  `--fallback-translator`, in the operator console's provider settings and connection test,
  and in `--dry-run` plans. Adding it was one chat adapter and one registry line — the
  extensibility the provider registries were built for.
- **Batch progress with ETA.** In multi-video runs, each finished video now prints an overall
  progress line — `📊 Batch progress: 7/20 videos · elapsed 21m00s · ~39m00s left` — with the
  ETA estimated from the average wall-time per completed video, and the summary reports the
  total. It's a plain line, not a rewriting progress bar, so it stays readable in the log file
  and when the output is piped; the per-video banner is unchanged.

## [1.1.0] - 2026-07-18

### Added

- **`--dry-run`.** Prints what a run would do — transcription model, translator and target,
  speech engine and voice, output path — and, most usefully, which cached steps it would
  reuse, so dubbing the same video into a second language shows up front that only
  translation and speech will rerun. It reports every blocker at once (a missing API key, a
  missing voice sample) instead of failing on the first, returns non-zero when it finds any,
  and writes nothing at all: no workspace, no log file.
- **Container image.** `docker run --rm -v "$PWD:/data" ghcr.io/akshinmrv/voxa clip.mp4
  --target_lang ru` — no Python, torch or ffmpeg on the host. Published to GHCR on each
  tagged release.
- **Speech-quality benchmark.** `scripts/benchmark.py` dubs one clip into several languages
  under `--quality-gate` and collects the round-trip word error rate per language;
  `docs/BENCHMARK.md` records a run across six languages together with its limitations.

## [1.0.1] - 2026-07-18

### Changed

- **The distribution is now published as `voxa-dub`.** The `voxa` name on PyPI belongs to an
  unrelated, abandoned package, so `pip install voxa` installed the wrong project entirely.
  Install with `pipx install voxa-dub` (or run it without installing: `uvx voxa-dub …`). The
  command it puts on your PATH is still **`voxa`**, and the import module is still `voxa`, so
  nothing changes once it is installed. Tagged releases now publish to PyPI automatically via
  Trusted Publishing.

### Added

- **Web frontend (`web/`).** A trilingual (EN/AZ/TR) public landing plus a local operator
  app, built with Next.js, Tailwind and next-intl. The landing is tuned for search and AI
  answer engines (hreflang, OpenGraph, JSON-LD, sitemap, robots, `llms.txt`); the operator
  app runs against `voxa serve`. A `public` build target swaps the app for a "run locally"
  notice so the landing can be deployed on its own.
- **`voxa serve`.** An optional FastAPI operator backend (behind the `[serve]` extra) that
  drives the pipeline per job and streams the seven-step progress over Server-Sent Events:
  `GET /api/options`, `POST /api/upload`, `POST /api/jobs`, `GET /api/jobs/{id}/events`, and
  result downloads. The core dubbing pipeline is unchanged — `serve` is a thin dispatch in
  the CLI.
- **CI** now also lints and builds the web frontend.

## [1.0.0] — 2026-07-10

First public release. Voxa was developed privately for some time before being opened; the
version number restarts at 1.0.0 rather than continuing a history nobody can see.

### Added

- **One-command dubbing.** `voxa video.mp4 --target_lang ru` transcribes, translates,
  synthesizes and mixes, with no API key required by default.
- **Four TTS engines** behind a `TTS_PROVIDERS` registry: `edge` (Microsoft neural voices),
  `openai` (instructable delivery), `piper` (fully offline), `xtts` (voice cloning).
- **Four translation backends** behind an `LLM_PROVIDERS` registry: `google`, `ollama`
  (local, private), `openai` and `anthropic`. LLM translation is context-aware — lines are
  translated in blocks so pronouns, gender, names and tone stay consistent — with automatic
  per-line fallback when a block response is malformed.
- **Anchored placement.** Each clip occupies the slot between its own source onset and the
  next line's onset. Over-runs are trimmed, short clips are padded, and the cursor is
  assigned rather than accumulated — so the dub cannot drift out of sync with the speaker.
- **Duration-matched translation.** The translator receives a character budget per line
  (`--speech-rate`), so a line fits its slot at a natural pace instead of being sped up.
- **No-slowdown fitting.** Clips are only ever sped up to fit; a short clip is padded with
  silence rather than stretched, which sounds dragged.
- **Word-onset refinement.** Segment starts are tightened to the first word's timestamp, so
  the dub doesn't begin before the speaker does.
- **Non-speech filtering.** Segments Whisper flags as likely non-speech (music intros it
  transcribed as phantom text) are dropped before synthesis.
- **Quality gate** (`--quality-gate`): each synthesized segment is transcribed back and
  scored for word error rate, clipping, near-silence and pacing, with a per-job report.
- **XTTS auto-regeneration**: XTTS sampling is stochastic, so a flagged segment is
  re-synthesized up to twice and the best-scoring take is kept.
- **LLM delivery direction** (`--detect-emotion`): an LLM tags each line with a short
  emotion/energy/pace instruction for OpenAI TTS, cached per job.
- **Self-hosted speech** (`--openai-tts-base-url`): route synthesis to any server exposing
  OpenAI's `/v1/audio/speech` — Chatterbox, LocalAI, Kokoro-FastAPI — with no API key and no
  extra Python dependency. This is the license-clean route to voice cloning.
- **`faster-whisper` backend** (`--whisper-backend faster`): 2-4× quicker, no torch, with
  built-in VAD.
- **Resumable runs.** Every step is checkpointed in `<video>_work/`; an interrupted job
  resumes. `--no-resume` forces a fresh start.
- **Preflight validation.** Missing input files and a missing ffmpeg are reported before any
  work begins, and ffmpeg's own error output is surfaced when it fails.
- **Structured logging** (`--log-format json`), `.env` loading, and JSON config defaults
  (`--config`).
- **Golden regression harness** covering the deterministic pipeline end to end, with no
  engine, network or API key required.
- Community health files, CI (lint + tests on Python 3.9–3.12), and Dependabot.

### Licensing

- Voxa is MIT and requires **no copyleft dependency**. The GPL-3.0 `pysrt` requirement was
  removed in favour of a built-in SubRip parser.
- Third-party engine licenses, the non-commercial status of the XTTS-v2 weights, and the
  unofficial nature of the `edge-tts` and `deep-translator` endpoints are documented in
  [NOTICE.md](NOTICE.md).

### Known limitations

- `--tts xtts` requires `coqui-tts`, whose model weights are **non-commercial** (CPML), and
  Coqui Inc. no longer exists to sell a commercial licence. Use `--openai-tts-base-url` with
  an MIT engine for commercial cloning.
- `--parallel` applies to the `google` and `ollama` translators only; LLM translators already
  batch whole blocks in one call.
- Synthesis requests are issued sequentially. For network-bound engines this is the main
  remaining performance headroom.

[Unreleased]: https://github.com/akshinmrv/Voxa/compare/v2.5.2...HEAD
[2.5.2]: https://github.com/akshinmrv/Voxa/compare/v2.5.1...v2.5.2
[2.5.1]: https://github.com/akshinmrv/Voxa/compare/v2.5.0...v2.5.1
[2.5.0]: https://github.com/akshinmrv/Voxa/compare/v2.4.0...v2.5.0
[2.4.0]: https://github.com/akshinmrv/Voxa/compare/v2.3.0...v2.4.0
[2.3.0]: https://github.com/akshinmrv/Voxa/compare/v2.2.0...v2.3.0
[2.2.0]: https://github.com/akshinmrv/Voxa/compare/v2.1.2...v2.2.0
[2.1.2]: https://github.com/akshinmrv/Voxa/compare/v2.1.1...v2.1.2
[2.1.1]: https://github.com/akshinmrv/Voxa/compare/v2.1.0...v2.1.1
[2.1.0]: https://github.com/akshinmrv/Voxa/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/akshinmrv/Voxa/compare/v1.18.0...v2.0.0
[1.18.0]: https://github.com/akshinmrv/Voxa/compare/v1.17.0...v1.18.0
[1.17.0]: https://github.com/akshinmrv/Voxa/compare/v1.16.0...v1.17.0
[1.16.0]: https://github.com/akshinmrv/Voxa/compare/v1.15.0...v1.16.0
[1.15.0]: https://github.com/akshinmrv/Voxa/compare/v1.14.2...v1.15.0
[1.14.2]: https://github.com/akshinmrv/Voxa/compare/v1.14.1...v1.14.2
[1.14.1]: https://github.com/akshinmrv/Voxa/compare/v1.14.0...v1.14.1
[1.14.0]: https://github.com/akshinmrv/Voxa/compare/v1.13.0...v1.14.0
[1.13.0]: https://github.com/akshinmrv/Voxa/compare/v1.12.0...v1.13.0
[1.12.0]: https://github.com/akshinmrv/Voxa/compare/v1.11.1...v1.12.0
[1.11.1]: https://github.com/akshinmrv/Voxa/compare/v1.11.0...v1.11.1
[1.11.0]: https://github.com/akshinmrv/Voxa/compare/v1.10.0...v1.11.0
[1.10.0]: https://github.com/akshinmrv/Voxa/compare/v1.9.1...v1.10.0
[1.9.1]: https://github.com/akshinmrv/Voxa/compare/v1.9.0...v1.9.1
[1.9.0]: https://github.com/akshinmrv/Voxa/compare/v1.8.0...v1.9.0
[1.8.0]: https://github.com/akshinmrv/Voxa/compare/v1.7.0...v1.8.0
[1.7.0]: https://github.com/akshinmrv/Voxa/compare/v1.6.4...v1.7.0
[1.6.4]: https://github.com/akshinmrv/Voxa/compare/v1.6.3...v1.6.4
[1.6.3]: https://github.com/akshinmrv/Voxa/compare/v1.6.2...v1.6.3
[1.6.2]: https://github.com/akshinmrv/Voxa/compare/v1.6.1...v1.6.2
[1.6.1]: https://github.com/akshinmrv/Voxa/compare/v1.6.0...v1.6.1
[1.6.0]: https://github.com/akshinmrv/Voxa/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/akshinmrv/Voxa/compare/v1.4.0...v1.5.0
[1.4.0]: https://github.com/akshinmrv/Voxa/compare/v1.3.1...v1.4.0
[1.3.1]: https://github.com/akshinmrv/Voxa/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/akshinmrv/Voxa/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/akshinmrv/Voxa/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/akshinmrv/Voxa/compare/v1.0.1...v1.1.0
[1.0.1]: https://github.com/akshinmrv/Voxa/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/akshinmrv/Voxa/releases/tag/v1.0.0
