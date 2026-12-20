"""One process of the engine-concurrency prototype (audit F-02/F-03, phase 3). It runs in an
engine's own environment, as Voxa's workers do, so it imports nothing from Voxa.

It loads the model, voices one line to warm it up, says READY on stdout and waits for a line
on stdin, so every process of an experiment starts voicing together and the GPU is measured
while they voice, not while they load. Then it voices its share of the lines (every
`--shards`-th, from `--shard`) with `--threads` threads sharing the one model, writes each
clip to `--out`, and the timings to `--out/probe-<shard>.json`.

  python engine_probe.py --engine voxcpm --lines lines.json --reference ref.wav --out dir
"""
import argparse
import json
import os
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

WORKERS = Path(__file__).resolve().parent.parent / "voxa_engines" / "workers"


def load(engine: str, optimize: bool):
    import torch
    threads = os.environ.get("OMP_NUM_THREADS", "")
    if threads.isdigit() and int(threads) > 0:
        torch.set_num_threads(int(threads))
    if engine == "voxcpm":
        from voxcpm import VoxCPM
        model = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False, device="cuda",
                                       optimize=optimize)
        rate = model.tts_model.sample_rate

        def speak(text, reference, lang):
            return model.generate(text=text, reference_wav_path=reference)
    elif engine == "chatterbox":
        sys.path.insert(0, str(WORKERS))
        import chatterbox_worker
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS
        model = ChatterboxMultilingualTTS.from_pretrained(device="cuda")
        chatterbox_worker.guard_short_lines()
        rate = model.sr

        def speak(text, reference, lang):
            wav = model.generate(text, language_id=lang, audio_prompt_path=reference,
                                 cfg_weight=0.5, exaggeration=0.5)
            return wav.squeeze(0).detach().cpu().numpy()
    else:
        raise SystemExit(f"unknown engine {engine}")
    return speak, rate


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", required=True)
    parser.add_argument("--lines", required=True)
    parser.add_argument("--reference", required=True)
    parser.add_argument("--lang", default="tr")
    parser.add_argument("--out", required=True)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--optimize", type=int, default=1)
    args = parser.parse_args()
    # READY and DONE get the real stdout to themselves; what the libraries print goes to stderr.
    replies = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr

    import soundfile as sf
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    lines = json.loads(Path(args.lines).read_text(encoding="utf-8"))
    mine = [(i, text) for i, text in enumerate(lines) if i % args.shards == args.shard]

    t0 = time.perf_counter()
    speak, rate = load(args.engine, bool(args.optimize))
    loaded = time.perf_counter() - t0
    t0 = time.perf_counter()
    speak("Merhaba, bu bir deneme cümlesidir.", args.reference, args.lang)
    warmup = time.perf_counter() - t0
    replies.write("READY\n")
    sys.stdin.readline()

    done, lock = [], threading.Lock()

    def one(item):
        i, text = item
        start = time.perf_counter()
        try:
            wav = speak(text, args.reference, args.lang)
            sf.write(str(out / f"line_{i}.wav"), wav, rate, subtype="PCM_16")
            row = {"i": i, "seconds": round(len(wav) / rate, 3), "error": None}
        except Exception as e:
            traceback.print_exc()
            row = {"i": i, "seconds": None, "error": f"{type(e).__name__}: {e}"[:300]}
        row.update(start=start, took=round(time.perf_counter() - start, 3),
                   thread=threading.get_ident())
        with lock:
            done.append(row)

    began = time.perf_counter()
    with ThreadPoolExecutor(max_workers=max(1, args.threads)) as pool:
        list(pool.map(one, mine))
    wall = time.perf_counter() - began
    for row in done:
        row["start"] = round(row["start"] - began, 3)
    result = {"engine": args.engine, "shard": args.shard, "shards": args.shards,
              "threads": args.threads, "optimize": bool(args.optimize),
              "load_seconds": round(loaded, 2), "warmup_seconds": round(warmup, 2),
              "wall_seconds": round(wall, 2), "sample_rate": rate,
              "lines": sorted(done, key=lambda r: r["i"])}
    (out / f"probe-{args.shard}.json").write_text(json.dumps(result, indent=1),
                                                  encoding="utf-8")
    replies.write("DONE\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
