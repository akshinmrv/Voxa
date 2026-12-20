# Benchmarks

The harness for the performance audit in [docs/AUDIT-2026-12-08.md](../docs/AUDIT-2026-12-08.md)
(section 7). It runs the same dubs before and after a change and records what each run
measured. Every number in [REPORT.md](REPORT.md) comes from a run. Nothing in it is estimated.

| File | What it is |
|---|---|
| `script_en.txt` | An English talk about dubbing, written for this benchmark. The test videos read it |
| `glossary.json` | 50 names a translation should leave as they are. Each is said in the script at least twice |
| `make_media.py` | Makes the test videos from the script |
| `manifest.json` | The test videos: file, sha256, length, lines, where they came from |
| `run.py` | Checks the videos, prepares a translation, runs a scenario and writes the report |
| `results/` | One JSON file per run |
| `REPORT.md` | The runs side by side, made by `run.py report` |

`media/` (the videos) and `work/` (the dubs' folders) are not in git.

## The test videos

Three videos of one synthetic English narrator (Microsoft Edge `en-US-AndrewNeural`) over
plain slides, made by `make_media.py` from `script_en.txt`:

| Video | Length | Lines |
|---|---|---|
| `talk-03m` | the script's first ~3 minutes | see `manifest.json` |
| `talk-10m` | the first ~10 minutes | |
| `talk-30m` | the whole script | |

Nothing in them is filmed or borrowed, so they can be shared and the runs repeated. A
synthetic voice in a quiet room is easier to transcribe than a person, so the recognition
numbers are better than real recordings would give. The speed, memory, drift and name numbers
are the point.

Edge does not return the same bytes every time, so a video made again has a different
sha256. `run.py` refuses a video that doesn't match `manifest.json`, so every result says
which file it measured. To use the same files on another machine, copy `media/` there. If
you make them again with `python benchmarks/make_media.py`, `manifest.json` is rewritten.

## Scenarios

| ID | What runs |
|---|---|
| B1 | one dub |
| B2 | three dubs at once, each using every core (`--threads <all cores>`), as Voxa did before its thread budget |
| B3 | three dubs at once, each with its share of the CPUs it can use (`VOXA_PARALLEL_JOBS=3`, the thread budget; since audit phase 1 the CPUs are the container's quota) |
| B4 | B3 with one shared pool of engine workers, as `voxa serve` keeps it (audit phase 3). No batched synthesis: neither VoxCPM2 nor Chatterbox takes a batch |
| B5 | One dub, then another, with one shared pool: the second finds the model loaded |

A dub starts in a new folder with a fresh copy of the video, so nothing is resumed. The
quality gate is on by default, so the flag count can be compared (`--no-gate` turns it off).
If `OMP_NUM_THREADS` is set, every dub keeps it, and B2 and B3 can't differ.

## What is measured

From each dub's `<video>_work/metrics.json`:
- the seven steps' times;
- lines voiced and seconds per line;
- median and worst drift;
- quality-gate flags;
- peak memory, and the VRAM of the `voxa` process (an engine worker's isn't in it);
- the device and the threads.

From the run itself:
- the wall time and the wall time per video minute;
- with `--price-per-hour`, a cost per video minute.

From the machine, where it has them (otherwise `null`):
- GPU `sm` average and p95, and the whole GPU's peak memory (every process's, the engine
  workers' too), from `nvidia-smi dmon -s um`;
- the CPU quota (cgroup v2 `cpu.max` or v1 CFS);
- CPU throttling from the cgroup's `cpu.stat` (v1 or v2);
- thread counts of the dubs and everything they started (psutil, else `/proc`).

Names come from `prepare`:
- the share of the glossary's uses that transcription heard, against the script;
- the share that translation kept unchanged, line against line.

A name counts with a suffix on it (`Whisper'ı`), and when it is split or joined differently
(`FF mpeg`, `HuggingFace`).

## Running it

On a GPU machine (Linux, NVIDIA, Voxa installed from this checkout or as `voxa`), from the
repository root:

```bash
python benchmarks/run.py verify                       # the videos match manifest.json

# Translate each video once, keep it, and count the names.
python benchmarks/run.py prepare --video talk-03m --lang tr --translator openai

# The scenarios, each on its own (they would compete with each other).
python benchmarks/run.py run --scenario B1 --video talk-03m --lang tr --tts voxcpm --price-per-hour 2.20
python benchmarks/run.py run --scenario B2 --video talk-03m --lang tr --tts voxcpm --price-per-hour 2.20
python benchmarks/run.py run --scenario B3 --video talk-03m --lang tr --tts voxcpm --price-per-hour 2.20

python benchmarks/run.py report                       # REPORT.md
```

Repeat with `talk-10m` and `talk-30m`. The audit's baseline is Turkish (`tr`) with VoxCPM2.
More `voxa` arguments go after `--`, for example `-- --whisper_model large-v3`.

`prepare` runs `voxa --review`: it transcribes and translates, then stops. The translation
goes to `media/<video>.translation_<lang>.json`, and the scenarios voice that file
(`--translation`). This keeps a slow or refusing translation service out of the speed
numbers, and every scenario says the same words. With `run --translator X`, each dub
translates for itself instead.

An API key for the translator is read from the environment, as `voxa` reads it. The
harness never prints or stores one.

Each run carries a label, by default the commit it ran (`--label` sets another). In
`REPORT.md` every label gets its own columns, so runs before and after a change stand side
by side, and a scenario run more than once under one label shows the mean of its runs and
their range: `270 [251–290, n=2]`. One run of the same scenario can differ from the next by
about 15% (two B1 runs on the A100 baseline took 251 s and 291 s), so run a scenario at
least twice before calling a smaller change a gain. A table is per CPU and GPU model; the
driver, kernel and CPU quota of each run are listed under it.

Keep the files in `results/`, and say what the machine was. `run.py` records the OS, CPU,
GPU, Python, ffmpeg and Voxa versions, but not the price or the provider.
