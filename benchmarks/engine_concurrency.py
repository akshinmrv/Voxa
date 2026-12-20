"""The engine-concurrency prototype (docs/AUDIT-2026-12-08.md, F-02/F-03, phase 3): whether a
cloning engine voices lines faster on one GPU when several are voiced at once, by several
processes each with its model (what a pool of workers would do) or by several threads sharing
one model (what one worker could do), and with or without torch.compile. Nothing in Voxa
changes; the numbers decide what phase 3 builds.

Each experiment starts its processes (engine_probe.py, in the engine's own environment),
waits until every one has loaded its model and warmed it up, then lets them voice the lines
together and measures that part alone: wall time, lines a minute, GPU use and memory. Then
the quality gate's ASR (faster-whisper small) hears every clip, for its word error rate.

  python benchmarks/engine_concurrency.py --engine voxcpm --reference ref.wav

Writes benchmarks/results/<date>-engines-<engine>.json.
"""
import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import run as bench  # noqa: E402

import voxa  # noqa: E402
import voxa_engines  # noqa: E402

# name: (processes, threads in each, torch.compile)
EXPERIMENTS = {
    "voxcpm": {
        "E1 one at a time": (1, 1, True),
        "E2 2 processes": (2, 1, True),
        "E2 3 processes": (3, 1, True),
        "E3 2 threads": (1, 2, True),
        "E3 3 threads": (1, 3, True),
        "E4 one at a time, no compile": (1, 1, False),
        "E3 2 threads, no compile": (1, 2, False),
        "E3 3 threads, no compile": (1, 3, False),
    },
    # Chatterbox has no torch.compile step to turn off.
    "chatterbox": {
        "E1 one at a time": (1, 1, True),
        "E2 2 processes": (2, 1, True),
        "E2 3 processes": (3, 1, True),
        "E3 2 threads": (1, 2, True),
        "E3 3 threads": (1, 3, True),
    },
}


def test_lines() -> list:
    """The 3-minute video's Turkish lines and the first 30 of the 10-minute one's, as Voxa
    hands them to an engine."""
    lines = []
    for video, take in (("talk-03m", None), ("talk-10m", 30)):
        given = json.loads(bench.translation_file(video, "tr").read_text(encoding="utf-8"))
        lines += [voxa.normalize_tts_text(row["text"]) for row in given[:take]]
    return [line for line in lines if line.strip()]


def experiment(engine: str, name: str, processes: int, threads: int, optimize: bool,
               lines_file: Path, reference: Path, out: Path) -> dict:
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    budget = max(1, voxa.effective_cpus() // processes)
    env = {**os.environ, "OMP_NUM_THREADS": str(budget), "MKL_NUM_THREADS": str(budget),
           "TORCHINDUCTOR_COMPILE_THREADS": str(budget), "PYTHONUNBUFFERED": "1"}
    procs = []
    for shard in range(processes):
        procs.append(subprocess.Popen(
            [str(voxa_engines.env_python(engine)), str(HERE / "engine_probe.py"),
             "--engine", engine, "--lines", str(lines_file), "--reference", str(reference),
             "--out", str(out), "--threads", str(threads), "--shard", str(shard),
             "--shards", str(processes), "--optimize", str(int(optimize))],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=open(out / f"probe-{shard}.log", "w"), text=True, env=env))
    for p in procs:
        if p.stdout.readline().strip() != "READY":
            for q in procs:
                q.kill()
            return {"experiment": name, "error": "a process didn't load; see its log"}
    sampler = bench.Sampler(every=1.0)
    sampler.pids = [p.pid for p in procs]
    sampler.start(out)
    began = time.perf_counter()
    for p in procs:
        p.stdin.write("go\n")
        p.stdin.flush()
    for p in procs:
        p.stdout.readline()
        p.wait()
    wall = time.perf_counter() - began
    machine = sampler.stop()
    probes = [json.loads(f.read_text()) for f in sorted(out.glob("probe-*.json"))]
    rows = [row for probe in probes for row in probe["lines"]]
    voiced = [r for r in rows if not r["error"]]
    audio = sum(r["seconds"] for r in voiced)
    return {
        "experiment": name, "processes": processes, "threads": threads, "compile": optimize,
        "lines": len(rows), "failed": len(rows) - len(voiced),
        "errors": sorted({r["error"] for r in rows if r["error"]})[:3],
        "wall_seconds": round(wall, 2),
        "lines_per_minute": round(60 * len(voiced) / wall, 2) if wall else None,
        "audio_seconds_per_second": round(audio / wall, 3) if wall else None,
        "line_seconds_mean": round(statistics.fmean(r["took"] for r in voiced), 2)
        if voiced else None,
        "load_seconds": [p["load_seconds"] for p in probes],
        "warmup_seconds": [p["warmup_seconds"] for p in probes],
        "gpu_sm": machine.get("gpu_sm"), "gpu_memory_mb": machine.get("gpu_memory_mb"),
        "out": str(out),
    }


def hear(result: dict, lines: list, lang: str) -> None:
    """The word error rate of every clip, as the quality gate measures it."""
    asr = voxa._get_gate_asr("small")
    out = Path(result["out"])
    rates, ratios = [], []
    for i, text in enumerate(lines):
        clip = out / f"line_{i}.wav"
        if not clip.exists():
            continue
        segments, _ = asr.transcribe(str(clip), language=lang)
        rates.append(voxa.word_error_rate(text, " ".join(s.text for s in segments)))
        ratios.append(voxa.sf.info(str(clip)).duration / max(1, len(text)))
    result["wer_mean"] = round(statistics.fmean(rates), 3) if rates else None
    result["wer_over_0_3"] = sum(r > 0.3 for r in rates)
    result["seconds_per_char"] = round(statistics.fmean(ratios), 4) if ratios else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--engine", choices=sorted(EXPERIMENTS), required=True)
    parser.add_argument("--reference", required=True, help="the voice to clone (a WAV)")
    parser.add_argument("--only", nargs="*", help="run only experiments starting with these")
    args = parser.parse_args()
    lines = test_lines()
    root = HERE / "work" / f"engines-{args.engine}"
    root.mkdir(parents=True, exist_ok=True)
    lines_file = root / "lines.json"
    lines_file.write_text(json.dumps(lines, ensure_ascii=False), encoding="utf-8")
    results = []
    for k, (name, (procs, threads, optimize)) in enumerate(EXPERIMENTS[args.engine].items()):
        if args.only and not any(name.startswith(o) for o in args.only):
            continue
        print(f"=== {name} {datetime.now():%H:%M:%S}", flush=True)
        result = experiment(args.engine, name, procs, threads, optimize, lines_file,
                            Path(args.reference), root / f"e{k}")
        if "error" not in result:
            hear(result, lines, "tr")
        print(json.dumps({k: v for k, v in result.items() if k != "out"}), flush=True)
        results.append(result)
    out = HERE / "results" / f"{datetime.now():%Y-%m-%d}-engines-{args.engine}.json"
    out.write_text(json.dumps({"engine": args.engine, "lines": len(lines),
                               "machine": bench.machine(), "label": bench.git_commit(),
                               "experiments": results}, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    print(f"result: {out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
