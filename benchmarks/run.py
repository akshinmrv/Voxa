"""Voxa's performance benchmark (docs/AUDIT-2026-12-08.md, section 7).

Runs the audit's scenarios on the videos in manifest.json and records what each run measured
in results/<date>-<time>-<scenario>-<video>-<lang>.json; `report` compares them in REPORT.md.

    B1  one dub
    B2  three dubs at once, each using every core (Voxa before its thread budget)
    B3  three dubs at once, each with its share of the cores (the thread budget, WP-06)
    B4  B3 with one shared model pool and batched synthesis: not built yet, so it is refused

Every number comes from a run: each dub's <video>_work/metrics.json (its steps, lines,
seconds per line, drift, quality-gate flags, memory, device, threads), the wall clock, and,
where the machine has them, GPU use from `nvidia-smi dmon`, CPU throttling from the cgroup's
cpu.stat and the dubs' thread counts. What a machine can't measure is recorded as null.

Usage::

    python benchmarks/run.py verify
    python benchmarks/run.py prepare --video talk-03m --lang de --translator ollama
    python benchmarks/run.py run --scenario B1 --video talk-03m --lang de --tts voxcpm
    python benchmarks/run.py report

`prepare` transcribes and translates a video once (voxa --review), keeps the translation in
media/<video>.translation_<lang>.json for `run` to use, so a slow or refused translation
service never shows up in the speed numbers, and counts how many of glossary.json's names
transcription heard and translation kept. See benchmarks/README.md.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCENARIOS = {
    "B1": {"jobs": 1, "share": True,
           "about": "one dub"},
    "B2": {"jobs": 3, "share": False,
           "about": "three dubs at once, each using every core"},
    "B3": {"jobs": 3, "share": True,
           "about": "three dubs at once, each with its share of the cores"},
    # The engine pool `voxa serve` keeps (voxa_engines.pool), run here the way the server
    # runs it: the dubs are voxa processes told where it is. No batched synthesis: neither
    # VoxCPM2 nor Chatterbox takes a batch (benchmarks/engine_concurrency.py).
    "B4": {"jobs": 3, "share": True, "pool": True,
           "about": "B3 with one shared pool of engine workers (audit phase 3)"},
    "B5": {"jobs": 2, "share": True, "pool": True, "one_after_another": True,
           "about": "one dub, then another, with one shared pool of engine workers"},
}
STAGES = ("extract_audio", "clean_audio", "transcription", "merge_sentences", "translation",
          "synthesis", "assembly")


# ── Names: did transcription hear them, did translation keep them ──

def words(text: str) -> List[str]:
    """Lower-case words and numbers, punctuation dropped. Pure."""
    return re.findall(r"\w+", text.casefold())


def count_term(text: str, term: str) -> int:
    """How many times `term` occurs in `text`, as whole words, ignoring case and punctuation.
    A suffix on its last word counts ("Whisper'ı", "APIs", "Hugging Faces"), and so does a
    name written apart or together ("FF mpeg", "HuggingFace"), but not a word of it split
    in two ("Vox as" for "Voxa's"): that is a different word. Pure."""
    parts = words(term)
    target = "".join(parts)
    if not target:
        return 0
    toks = words(text)
    count, i = 0, 0
    while i < len(toks):
        n = len(parts)
        matched = 0
        if (toks[i:i + n - 1] == parts[:-1] and i + n - 1 < len(toks)
                and toks[i + n - 1].startswith(parts[-1])):
            matched = n                             # word for word, a suffix on the last
        elif toks[i].startswith(target):
            matched = 1                             # written together, maybe with a suffix
        else:
            joined = ""
            for k in range(i, min(len(toks), i + n + 2)):
                joined += toks[k]
                if joined == target:
                    matched = k - i + 1             # written apart differently
                    break
                if not target.startswith(joined):
                    break
        if matched:
            count += 1
            i += matched
        else:
            i += 1
    return count


def asr_heard(reference: Sequence[str], transcript: Sequence[str],
              terms: Iterable[str]) -> Dict:
    """Of each term's uses in the reference text, how many the transcript has (at most as
    many as were said). Pure."""
    ref, heard = " ".join(reference), " ".join(transcript)
    per = {}
    for term in terms:
        said = count_term(ref, term)
        if said:
            per[term] = {"said": said, "heard": min(said, count_term(heard, term))}
    return _rate(per, "said", "heard")


def translation_kept(pairs: Sequence[Tuple[str, str]], terms: Iterable[str]) -> Dict:
    """Of each term's uses in the source lines, how many the translated line beside it still
    has unchanged. Pure."""
    per: Dict[str, Dict[str, int]] = {}
    for term in terms:
        used = kept = 0
        for source, target in pairs:
            n = count_term(source, term)
            if n:
                used += n
                kept += min(n, count_term(target, term))
        if used:
            per[term] = {"used": used, "kept": kept}
    return _rate(per, "used", "kept")


def _rate(per: Dict[str, Dict[str, int]], total_key: str, ok_key: str) -> Dict:
    total = sum(v[total_key] for v in per.values())
    ok = sum(v[ok_key] for v in per.values())
    return {"rate": round(ok / total, 4) if total else None, total_key: total, ok_key: ok,
            "missed": sorted(t for t, v in per.items() if v[ok_key] < v[total_key]),
            "terms": per}


# ── What the machine reports ──

def parse_cpu_stat(text: str) -> Dict[str, int]:
    """A cgroup cpu.stat file (v1 or v2) as numbers. Pure."""
    out = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("-").isdigit():
            out[parts[0]] = int(parts[1])
    return out


CPU_STAT_PATHS = ("/sys/fs/cgroup/cpu.stat",                 # v2
                  "/sys/fs/cgroup/cpu,cpuacct/cpu.stat",     # v1
                  "/sys/fs/cgroup/cpu/cpu.stat")


def read_cpu_stat(paths: Sequence[str] = CPU_STAT_PATHS) -> Optional[Dict[str, int]]:
    for path in paths:
        try:
            stat = parse_cpu_stat(Path(path).read_text())
        except OSError:
            continue
        if "nr_throttled" in stat:
            return stat
    return None


def throttling(before: Optional[Dict[str, int]], after: Optional[Dict[str, int]]) -> Dict:
    """How many CPU periods the cgroup was held back in between, and their share. Pure."""
    if not before or not after:
        return {"nr_throttled": None, "nr_periods": None, "throttled_pct": None}
    throttled = after.get("nr_throttled", 0) - before.get("nr_throttled", 0)
    periods = after.get("nr_periods", 0) - before.get("nr_periods", 0)
    return {"nr_throttled": throttled, "nr_periods": periods,
            "throttled_pct": round(100 * throttled / periods, 2) if periods else None}


def parse_dmon(text: str, name: str = "sm") -> List[float]:
    """One column of `nvidia-smi dmon -s um` output, every GPU's samples: `sm` (% of the time
    a kernel ran) or `fb` (MB of GPU memory in use, by every process). Pure."""
    column, values = None, []
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "#":
            if name in parts:
                column = parts.index(name) - 1      # the header's "#" isn't a column
            continue
        if column is not None and column < len(parts):
            try:
                values.append(float(parts[column]))
            except ValueError:
                pass                                # "-": not sampled
    return values


def p95(values: Sequence[float]) -> Optional[float]:
    """The nearest-rank 95th percentile. Pure."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, -(-95 * len(ordered) // 100) - 1)]


def summarize(values: Sequence[float]) -> Dict:
    return {"avg": round(statistics.fmean(values), 1) if values else None,
            "p95": p95(values), "samples": len(values)}


def thread_count(pids: Sequence[int]) -> Optional[int]:
    """Threads in these processes and everything they started, or None where it can't be
    read (psutil, else /proc)."""
    try:
        import psutil
    except ImportError:
        psutil = None
    if psutil is not None:
        total = 0
        for pid in pids:
            try:
                proc = psutil.Process(pid)
                for p in [proc, *proc.children(recursive=True)]:
                    try:
                        total += p.num_threads()
                    except psutil.Error:
                        pass
            except psutil.Error:
                pass
        return total
    proc_dir = Path("/proc")
    if not proc_dir.is_dir():
        return None
    children: Dict[int, List[int]] = {}
    for stat in proc_dir.glob("[0-9]*/stat"):
        try:
            fields = stat.read_text().rsplit(")", 1)[1].split()
            children.setdefault(int(fields[1]), []).append(int(stat.parent.name))
        except (OSError, IndexError, ValueError):
            continue
    total, todo = 0, list(pids)
    while todo:
        pid = todo.pop()
        todo += children.get(pid, [])
        try:
            for line in (proc_dir / str(pid) / "status").read_text().splitlines():
                if line.startswith("Threads:"):
                    total += int(line.split()[1])
        except (OSError, ValueError):
            pass
    return total


class Sampler:
    """Thread counts every `every` seconds, and `nvidia-smi dmon` alongside, while dubs run."""

    def __init__(self, every: float = 5.0):
        self.every = every
        self.threads: List[int] = []
        self.pids: List[int] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._dmon: Optional[subprocess.Popen] = None
        self._dmon_out: Optional[Path] = None

    def start(self, out_dir: Path) -> None:
        if shutil.which("nvidia-smi"):
            self._dmon_out = out_dir / "dmon.txt"
            self._dmon = subprocess.Popen(
                ["nvidia-smi", "dmon", "-s", "um", "-d", str(int(self.every))],
                stdout=open(self._dmon_out, "w"), stderr=subprocess.DEVNULL)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.wait(self.every):
            n = thread_count(self.pids) if self.pids else None
            if n is not None:
                self.threads.append(n)

    def stop(self) -> Dict:
        self._stop.set()
        self._thread.join()
        sm: List[float] = []
        fb: List[float] = []
        if self._dmon is not None:
            self._dmon.terminate()
            try:
                self._dmon.wait(10)
            except subprocess.TimeoutExpired:
                self._dmon.kill()
            text = self._dmon_out.read_text(errors="replace")
            sm, fb = parse_dmon(text, "sm"), parse_dmon(text, "fb")
        return {"gpu_sm": summarize(sm) if self._dmon is not None else None,
                # The whole GPU's memory, engine workers' included: a dub's metrics.json
                # (peak_vram_mb) sees only its own process.
                "gpu_memory_mb": {"peak": max(fb), "avg": round(statistics.fmean(fb))}
                if fb else None,
                "threads": {"max": max(self.threads), "avg": round(statistics.fmean(
                    self.threads), 1)} if self.threads else None}


def cpu_quota() -> Optional[float]:
    """The container's CPU quota in CPUs (cgroup v2 cpu.max, else v1 CFS), or None."""
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        return int(quota) / int(period) if quota != "max" else None
    except (OSError, ValueError):
        pass
    try:
        quota = int(Path("/sys/fs/cgroup/cpu/cpu.cfs_quota_us").read_text())
        period = int(Path("/sys/fs/cgroup/cpu/cpu.cfs_period_us").read_text())
        return quota / period if quota > 0 and period > 0 else None
    except (OSError, ValueError):
        return None


def git_commit() -> Optional[str]:
    """The checkout's commit, the default label of a run; None outside git."""
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                             capture_output=True, text=True, timeout=20)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def machine() -> Dict:
    """What ran the benchmark: enough to never mix two machines in one table."""
    info = {"os": platform.platform(), "python": platform.python_version(),
            "cpu": platform.processor() or platform.machine(), "cpus": os.cpu_count(),
            "affinity": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity")
            else None, "cpu_quota": cpu_quota(), "gpu": None,
            "omp_num_threads": os.environ.get("OMP_NUM_THREADS")}
    try:
        cpuinfo = Path("/proc/cpuinfo").read_text()
        name = re.search(r"model name\s*:\s*(.+)", cpuinfo)
        if name:
            info["cpu"] = name.group(1).strip()
    except OSError:
        pass
    if shutil.which("nvidia-smi"):
        try:
            info["gpu"] = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
                 "--format=csv,noheader"], capture_output=True, text=True,
                timeout=20).stdout.strip() or None
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        out = subprocess.run([*voxa_command(), "--version"], capture_output=True, text=True,
                             timeout=60)
        info["voxa"] = (out.stdout or out.stderr).strip().splitlines()[-1]
    except (OSError, subprocess.SubprocessError, IndexError):
        info["voxa"] = None
    try:
        info["ffmpeg"] = subprocess.run(["ffmpeg", "-version"], capture_output=True,
                                        text=True, timeout=20).stdout.split("\n")[0]
    except (OSError, subprocess.SubprocessError):
        info["ffmpeg"] = None
    return info


# ── The videos ──

def load_manifest(path: Path = HERE / "manifest.json") -> Dict[str, Dict]:
    return {v["id"]: v for v in json.loads(path.read_text(encoding="utf-8"))["videos"]}


def sha256(path: Path) -> str:
    import hashlib
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check_video(entry: Dict) -> Path:
    path = HERE / entry["file"]
    if not path.exists():
        sys.exit(f"{entry['id']}: {path} is missing; make it with benchmarks/make_media.py "
                 f"or copy it there (see benchmarks/README.md)")
    if sha256(path) != entry["sha256"]:
        sys.exit(f"{entry['id']}: {path} is not the file manifest.json names (sha256 differs); "
                 f"a result would not say which video it measured")
    return path


def voxa_command() -> List[str]:
    """This checkout's voxa.py, else the installed voxa."""
    script = ROOT / "voxa.py"
    return [sys.executable, str(script)] if script.exists() else ["voxa"]


def fresh_copy(video: Path, job_dir: Path) -> Path:
    """The video in a new, empty folder, so the dub starts from nothing (no resume)."""
    if job_dir.exists():
        shutil.rmtree(job_dir)
    job_dir.mkdir(parents=True)
    copy = job_dir / video.name
    try:
        os.link(video, copy)
    except OSError:
        shutil.copy2(video, copy)
    return copy


def translation_file(video_id: str, lang: str) -> Path:
    return HERE / "media" / f"{video_id}.translation_{lang}.json"


def terms_file(video_id: str, lang: str) -> Path:
    return HERE / "media" / f"{video_id}.terms_{lang}.json"


# ── Commands ──

def cmd_verify(args) -> int:
    for entry in load_manifest().values():
        check_video(entry)
        print(f"{entry['id']}: ok ({entry['seconds'] / 60:.1f} min, {entry['lines']} lines)")
    return 0


def glossary_args(args) -> List[str]:
    """With --glossary, voxa's --glossary and a file of glossary.json's terms, kept as they
    are (audit F-05)."""
    if not getattr(args, "glossary", False):
        return []
    path = HERE / "work" / "glossary.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    terms = json.loads((HERE / "glossary.json").read_text(encoding="utf-8"))["terms"]
    path.write_text("\n".join(terms) + "\n", encoding="utf-8")
    return ["--glossary", str(path)]


def cmd_prepare(args) -> int:
    entry = load_manifest()[args.video]
    video = check_video(entry)
    job = HERE / "work" / f"prepare-{args.video}-{args.lang}"
    copy = job / video.name
    if not copy.exists() or sha256(copy) != entry["sha256"]:
        fresh_copy(video, job)      # else voxa resumes: a second try skips transcription
    cmd = [*voxa_command(), str(copy), "--target_lang", args.lang,
           "--translator", args.translator, "--review", "--output-dir", str(job),
           *glossary_args(args), *args.voxa_args]
    print("$", " ".join(cmd))
    with open(job / "voxa.out", "w", encoding="utf-8") as log:
        status = subprocess.run(cmd, cwd=job, stdout=log, stderr=subprocess.STDOUT).returncode
    work = job / f"{video.stem}_work"
    if status != 0 or not (work / "translated.json").exists():
        print(f"voxa stopped with {status}; see {job / 'voxa.out'}")
        return 1
    translated = json.loads((work / "translated.json").read_text(encoding="utf-8"))
    merged = json.loads((work / "merged_sentences.json").read_text(encoding="utf-8"))
    transcript = json.loads((work / "transcript.json").read_text(encoding="utf-8"))
    reference = json.loads((HERE / entry["reference"]).read_text(encoding="utf-8"))
    glossary = json.loads((HERE / "glossary.json").read_text(encoding="utf-8"))["terms"]
    shutil.copy2(work / "translated.json", translation_file(args.video, args.lang))
    pairs = ([(m["text"], t["text"]) for m, t in zip(merged, translated)]
             if len(merged) == len(translated) else [])
    terms = {
        "video": args.video, "lang": args.lang, "translator": args.translator,
        "asr": asr_heard([r["text"] for r in reference], [s["text"] for s in transcript],
                         glossary),
        "translation": translation_kept(pairs, glossary) if pairs else None,
        "made": datetime.now().isoformat(timespec="seconds"),
    }
    terms_file(args.video, args.lang).write_text(json.dumps(terms, indent=2, ensure_ascii=False),
                                                 encoding="utf-8")
    terms["glossary"] = bool(args.glossary)
    kind = f"{args.translator}{'-glossary' if args.glossary else ''}"
    out = (HERE / "results"
           / f"{datetime.now():%Y-%m-%d}-terms-{kind}-{args.video}-{args.lang}.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({**terms, "machine": machine()}, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    asr, kept = terms["asr"], terms["translation"]
    print(f"names heard: {asr['heard']}/{asr['said']}"
          + (f", kept in translation: {kept['kept']}/{kept['used']}" if kept else
             " (translation not compared: its lines don't match the sentences one for one)"))
    print(f"translation: {translation_file(args.video, args.lang)}\nresult: {out}")
    return 0


def job_metrics(job: Path, stem: str) -> Optional[Dict]:
    try:
        return json.loads((job / f"{stem}_work" / "metrics.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def combine(jobs: List[Dict], wall: float, media_seconds: float) -> Dict:
    """One scenario's numbers from its dubs' metrics.json files. Pure."""
    done = [j for j in jobs if j and j.get("status") == "done"]

    def mean(values):
        values = [v for v in values if v is not None]
        return round(statistics.fmean(values), 2) if values else None

    stages = {s: mean([(j.get("stages", {}).get(s) or {}).get("seconds") for j in done])
              for s in STAGES}
    drift = [j.get("drift_ms") or {} for j in done]
    flagged = [j.get("flagged") for j in done if j.get("flagged") is not None]
    minutes = media_seconds * len(jobs) / 60
    return {
        "dubs": len(jobs), "done": len(done), "wall_seconds": round(wall, 2),
        "wall_seconds_per_video_minute": round(wall / minutes, 2) if minutes else None,
        "stages_mean_seconds": stages,
        "sec_per_line": mean([j.get("sec_per_line") for j in done]),
        "lines": mean([j.get("lines") for j in done]),
        "peak_memory_mb": max((j.get("peak_memory_mb") or 0 for j in done), default=None)
        or None,
        "peak_vram_mb": max((j.get("peak_vram_mb") or 0 for j in done), default=None) or None,
        "threads_per_dub": sorted({j.get("threads") for j in done if j.get("threads")}),
        "device": sorted({j.get("device") for j in done if j.get("device")}),
        "flagged_per_dub": mean(flagged),
        "drift_ms": {"median": mean([d.get("median") for d in drift]),
                     "max": max((d["max"] for d in drift if d.get("max") is not None),
                                default=None)},
    }


def cmd_run(args) -> int:
    scenario = SCENARIOS[args.scenario]
    if scenario.get("unavailable"):
        print(f"{args.scenario} ({scenario['about']}) isn't built yet, so it has no numbers; "
              f"nothing was run.")
        return 2
    entry = load_manifest()[args.video]
    video = check_video(entry)
    given = translation_file(args.video, args.lang)
    # --translator translates in every dub, even where prepare left a translation.
    use_given = given.exists() and not args.translator
    if not use_given and not args.translator:
        sys.exit(f"no {given.name}: run `prepare` first, or pass --translator to translate "
                 f"in every dub")
    cpus = os.cpu_count() or 1
    if os.environ.get("OMP_NUM_THREADS"):
        print(f"note: OMP_NUM_THREADS={os.environ['OMP_NUM_THREADS']} is set and every dub "
              f"keeps it, so B2 and B3 can't differ in threads")

    stamp = datetime.now()
    base = HERE / "work" / f"{stamp:%Y%m%d-%H%M%S}-{args.scenario}-{args.video}-{args.lang}"
    commands, envs, jobs = [], [], []
    for k in range(scenario["jobs"]):
        job = base / f"dub{k + 1}"
        copy = fresh_copy(video, job)
        cmd = [*voxa_command(), str(copy), "--target_lang", args.lang, "--tts", args.tts,
               "--output-dir", str(job)]
        cmd += (["--translation", str(given)] if use_given
                else ["--translator", args.translator])
        if args.gate:
            cmd.append("--quality-gate")
        cmd += glossary_args(args)
        env = dict(os.environ, VOXA_NO_UPDATE_CHECK="1")
        if scenario["share"]:
            env["VOXA_PARALLEL_JOBS"] = str(scenario["jobs"])
        else:
            cmd += ["--threads", str(cpus)]
        cmd += args.voxa_args
        commands.append(cmd)
        envs.append(env)
        jobs.append(job)
    print("$", " ".join(commands[0]))

    pool = None
    if scenario.get("pool"):
        sys.path.insert(0, str(ROOT))
        from voxa_engines.pool import EnginePool
        usable = min(cpus, int(cpu_quota() or cpus))
        threads = str(max(1, usable // scenario["jobs"]))
        pool = EnginePool(base / "engines", env={} if os.environ.get("OMP_NUM_THREADS") else
                          {name: threads for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS",
                                                      "OPENBLAS_NUM_THREADS",
                                                      "NUMEXPR_NUM_THREADS",
                                                      "TORCHINDUCTOR_COMPILE_THREADS")},
                          dubs_at_once=lambda: scenario["jobs"])
        endpoint = pool.start()
        for env in envs:
            env["VOXA_ENGINE_POOL"] = endpoint

    sampler = Sampler(args.every)
    before = read_cpu_stat()
    sampler.start(base)
    began = time.perf_counter()
    codes = []
    try:
        if scenario.get("one_after_another"):
            for cmd, env, job in zip(commands, envs, jobs):
                with open(job / "voxa.out", "w", encoding="utf-8") as log:
                    proc = subprocess.Popen(cmd, cwd=job, env=env, stdout=log,
                                            stderr=subprocess.STDOUT)
                    # with a pool, the harness: the dubs and the pool's workers are its children
                    sampler.pids = [os.getpid()] if pool else [proc.pid]
                    codes.append(proc.wait())
        else:
            procs = []
            for cmd, env, job in zip(commands, envs, jobs):
                log = open(job / "voxa.out", "w", encoding="utf-8")
                procs.append((subprocess.Popen(cmd, cwd=job, env=env, stdout=log,
                                               stderr=subprocess.STDOUT), log))
            sampler.pids = [os.getpid()] if pool else [p.pid for p, _ in procs]
            for proc, log in procs:
                codes.append(proc.wait())
                log.close()
        wall = time.perf_counter() - began
        sampled = sampler.stop()
        after = read_cpu_stat()
    finally:
        if pool is not None:
            pool.close()

    per_job = [job_metrics(job, video.stem) for job in jobs]
    result = {
        "scenario": args.scenario, "about": scenario["about"],
        "video": {"id": args.video, "sha256": entry["sha256"], "seconds": entry["seconds"]},
        "lang": args.lang, "tts": args.tts, "quality_gate": args.gate,
        "translation": "given (prepare)" if use_given else args.translator,
        "glossary": bool(args.glossary),
        "label": args.label if args.label is not None else git_commit(),
        "extra_args": args.voxa_args, "exit_codes": codes,
        "started": stamp.isoformat(timespec="seconds"),
        "summary": {**combine(per_job, wall, entry["seconds"]), **sampled,
                    "cpu_throttling": throttling(before, after)},
        "terms": (json.loads(terms_file(args.video, args.lang).read_text(encoding="utf-8"))
                  if terms_file(args.video, args.lang).exists() else None),
        "dubs": per_job, "machine": machine(), "work": str(base),
    }
    if args.price_per_hour is not None:
        minutes = entry["seconds"] * scenario["jobs"] / 60
        result["summary"]["cost_per_video_minute"] = round(
            args.price_per_hour * wall / 3600 / minutes, 4)
    out = (HERE / "results"
           / f"{stamp:%Y-%m-%d-%H%M%S}-{args.scenario}-{args.video}-{args.lang}.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    failed = [i + 1 for i, c in enumerate(codes) if c != 0]
    print(f"{args.scenario}: {wall:.0f} s for {len(jobs)} dub(s)"
          + (f"; dub {failed} failed, see {base}" if failed else "") + f"\nresult: {out}")
    return 1 if failed else 0


# ── The report ──

ROWS = [
    ("Wall time (s)", lambda s: s.get("wall_seconds")),
    ("Wall s per video minute", lambda s: s.get("wall_seconds_per_video_minute")),
    *[(f"{stage} (s, mean)", (lambda st: lambda s: (s.get("stages_mean_seconds") or {})
                              .get(st))(stage)) for stage in STAGES],
    ("Seconds per line", lambda s: s.get("sec_per_line")),
    ("GPU sm avg (%)", lambda s: (s.get("gpu_sm") or {}).get("avg")),
    ("GPU sm p95 (%)", lambda s: (s.get("gpu_sm") or {}).get("p95")),
    ("CPU throttled (%)", lambda s: (s.get("cpu_throttling") or {}).get("throttled_pct")),
    ("Threads (max)", lambda s: (s.get("threads") or {}).get("max")),
    ("Peak memory (MB)", lambda s: s.get("peak_memory_mb")),
    ("GPU memory peak (MB, whole GPU)", lambda s: (s.get("gpu_memory_mb") or {}).get("peak")),
    ("Peak VRAM, voxa process (MB)", lambda s: s.get("peak_vram_mb")),
    ("Quality gate flags per dub", lambda s: s.get("flagged_per_dub")),
    ("Drift median (ms)", lambda s: (s.get("drift_ms") or {}).get("median")),
    ("Drift max (ms)", lambda s: (s.get("drift_ms") or {}).get("max")),
    ("Cost per video minute", lambda s: s.get("cost_per_video_minute")),
]


def shown(value: float) -> float:
    """A number as the report prints it: two decimals, or three significant digits below 1,
    so a cost of 0.0151 a minute isn't printed as 0.02. Pure."""
    return round(value, 2) if abs(value) >= 1 else float(f"{value:.3g}")


def change(value, baseline) -> str:
    """The value, and its change from the baseline in percent, worked out before either is
    rounded. Pure."""
    if value is None:
        return "–"
    text = f"{shown(value):g}" if isinstance(value, (int, float)) else str(value)
    if isinstance(value, (int, float)) and isinstance(baseline, (int, float)) and baseline:
        percent = round(100 * (value - baseline) / baseline)
        text += f" ({percent:+d}%)"  # an int, so under half a percent is +0%, not -0%
    return text


def cell(values: Sequence, baseline) -> str:
    """One scenario's value in the report: a run's, or the mean of its repeats with their
    range, and the change from the baseline. Pure."""
    numbers = [v for v in values if isinstance(v, (int, float))]
    if len(numbers) < 2:
        return change(numbers[0] if numbers else next((v for v in values if v is not None),
                                                      None), baseline)
    text = change(statistics.fmean(numbers), baseline)
    spread = (f" [{min(numbers):g}–{max(numbers):g}, n={len(numbers)}]"
              if min(numbers) != max(numbers) else f" [n={len(numbers)}]")
    return text.replace(" (", spread + " (", 1) if " (" in text else text + spread


def _mean(values: Sequence):
    numbers = [v for v in values if isinstance(v, (int, float))]
    return statistics.fmean(numbers) if numbers else None


def report(results: List[Dict]) -> str:
    """REPORT.md from result files: one table per CPU, GPU, video, language and voice, its
    scenarios side by side against the first (B1 where it ran). A scenario run again with
    the same label shows the mean of its runs and their range; runs with another label (by
    default the commit they ran) get columns of their own. Pure."""
    groups: Dict[Tuple, List[Dict]] = {}
    for r in results:
        if "scenario" not in r:
            continue
        gpu = (r["machine"].get("gpu") or "").split(",")[0].strip() or None
        key = (r["machine"].get("cpu"), gpu, r["video"]["id"], r["lang"], r["tts"],
               r.get("quality_gate"), " ".join(r.get("extra_args") or []))
        groups.setdefault(key, []).append(r)
    out = ["# Benchmark report", "",
           "Made by `python benchmarks/run.py report` from `benchmarks/results/*.json`; every "
           "number is from a run. Changes are against the first scenario in each table. A "
           "column of repeated runs shows their mean, then [lowest–highest, n=runs]. "
           "See README.md for the scenarios.", ""]
    if not groups:
        out.append("No results yet.")
    for (cpu, gpu, vid, lang, tts, gate, extra), runs in sorted(
            groups.items(), key=lambda kv: [str(x) for x in kv[0]]):
        columns: Dict[str, List[Dict]] = {}
        first: Dict[Optional[str], str] = {}
        for r in sorted(runs, key=lambda r: r["started"]):
            label = r.get("label")
            first.setdefault(label, r["started"])
            columns.setdefault(r["scenario"] + (f" @{label}" if label else ""), []).append(r)
        order = sorted(columns, key=lambda c: (" @" in c, first[columns[c][0].get("label")],
                                               columns[c][0]["scenario"]))
        base = order[0]
        details = sorted({f"{r['machine'].get('gpu') or 'no GPU'}; {r['machine'].get('os')}"
                          + (f"; CPU quota {r['machine']['cpu_quota']:g}"
                             if r["machine"].get("cpu_quota") else "") for r in runs})
        out += [f"## {vid} → {lang}, {tts}" + (", quality gate" if gate else "")
                + (f", `{extra}`" if extra else ""), "",
                f"CPU: {cpu}; GPU: {gpu or 'none'}", "",
                *[f"- {d}" for d in details], "",
                "| Metric | " + " | ".join(order) + " |",
                "|---|" + "---|" * len(order)]
        for label, get in ROWS:
            baseline = _mean([get(r["summary"]) for r in columns[base]])
            cells = [cell([get(r["summary"]) for r in columns[c]], baseline) for c in order]
            if any(c != "–" for c in cells):
                out.append(f"| {label} | " + " | ".join(cells) + " |")
        terms = next((r.get("terms") for c in order for r in columns[c] if r.get("terms")),
                     None)
        if terms:
            asr, kept = terms.get("asr") or {}, terms.get("translation") or {}
            out += ["", f"Names ({terms.get('translator')}): heard "
                        f"{asr.get('heard')}/{asr.get('said')}"
                        + (f", kept in translation {kept.get('kept')}/{kept.get('used')}"
                           if kept else "")
                        + (f"; missed: {', '.join(kept.get('missed', []))}"
                           if kept and kept.get("missed") else "")]
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def cmd_report(args) -> int:
    results = []
    for path in sorted((HERE / "results").glob("*.json")):
        try:
            results.append(json.loads(path.read_text(encoding="utf-8")))
        except ValueError:
            print(f"skipped {path.name}: not JSON")
    (HERE / "REPORT.md").write_text(report(results), encoding="utf-8")
    print(f"{HERE / 'REPORT.md'}: {sum('scenario' in r for r in results)} runs")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("verify", help="check the videos against manifest.json")
    prep = sub.add_parser("prepare", help="transcribe and translate once; count the names")
    prep.add_argument("--video", required=True)
    prep.add_argument("--lang", required=True)
    prep.add_argument("--translator", default="google")
    run = sub.add_parser("run", help="run one scenario")
    run.add_argument("--scenario", required=True, choices=sorted(SCENARIOS))
    run.add_argument("--video", required=True)
    run.add_argument("--lang", required=True)
    run.add_argument("--tts", default="voxcpm", help="speech engine (default: voxcpm)")
    run.add_argument("--translator", default=None,
                     help="translate in every dub instead of using prepare's translation")
    run.add_argument("--no-gate", dest="gate", action="store_false",
                     help="leave the quality gate off (it is on, for the flag count)")
    run.add_argument("--every", type=float, default=5.0, help="sampling interval, seconds")
    run.add_argument("--price-per-hour", type=float, default=None,
                     help="the machine's price per hour, for a cost per video minute")
    run.add_argument("--label", default=None,
                     help="what this run measures, e.g. baseline (default: the git commit); "
                          "the report gives each label its own columns")
    sub.add_parser("report", help="write REPORT.md from results/")
    for p in (prep, run):
        p.add_argument("--glossary", action="store_true",
                       help="keep glossary.json's terms as they are (voxa --glossary)")
        p.add_argument("voxa_args", nargs="*", help="more voxa arguments, after --")
    args = ap.parse_args(argv)
    return {"verify": cmd_verify, "prepare": cmd_prepare, "run": cmd_run,
            "report": cmd_report}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
