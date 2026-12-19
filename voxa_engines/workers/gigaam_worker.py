"""GigaAM worker for Voxa. It runs in GigaAM's own environment (see voxa_engines), so it
imports nothing from Voxa, and answers one JSON request per line:

  {"cmd": "load", "device": null}
      -> {"progress": 0.4} lines while the model downloads (once, about 1.6 GB), then
         {"ok": true, "device": "cpu", "languages": ["ru", "en", ...]}
  {"cmd": "transcribe", "input": "speech.wav", "language": "az" or null, "output": "t.json"}
      -> {"ok": true, "segments": 41, "seconds": 812.4}
  {"cmd": "quit"}
      -> {"ok": true}

The input is any audio file FFmpeg reads; Voxa sends 16 kHz mono. GigaAM's own voice activity
detector splits it into pieces of up to 30 seconds, each transcribed on its own, so a long
video needs no more memory than a short one. The output is a JSON list of those pieces, as
{"start", "end", "text", "words": [[word, start, end], ...]} in seconds, from the model's
end-to-end head, which writes punctuation, capitals and digits. A null language lets the
model take it from the speech.

A failed request answers {"ok": false, "error": "..."} and the worker keeps serving.
"""
import hashlib
import json
import os
import sys
import traceback
import urllib.request

MODEL = "multilingual_v2_rnnt"


def _use_thread_budget(torch) -> None:
    """Keep to the threads Voxa gave this worker: OMP_NUM_THREADS, its share of the CPUs
    (audit F-01). Without it torch sizes its pool from every core the machine shows."""
    threads = os.environ.get("OMP_NUM_THREADS", "")
    if threads.isdigit() and int(threads) > 0:
        torch.set_num_threads(int(threads))


def _md5(path):
    """GigaAM's own checksum reads the whole 1.6 GB file into memory first; this streams it."""
    digest = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url, path, send):
    """Fetch the model once, saying how far it has got, to a .part file renamed when whole,
    so a download that stops leaves nothing GigaAM would take for the model."""
    if os.path.exists(path):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    part = path + ".part"
    with urllib.request.urlopen(url, timeout=60) as source, open(part, "wb") as out:
        total = int(source.info().get("Content-Length") or 0)
        done, said = 0, 0.0
        while True:
            block = source.read(1 << 20)
            if not block:
                break
            out.write(block)
            done += len(block)
            if total and done / total - said >= 0.01:
                said = done / total
                send({"progress": round(said, 3)})
    if total and done != total:
        os.remove(part)
        raise IOError(f"the download of {url} stopped at {done} of {total} bytes")
    os.replace(part, path)


def load(request, send):
    import gigaam
    import torch
    _use_thread_budget(torch)
    gigaam.hash_path = _md5
    device = request.get("device") or ("cuda" if torch.cuda.is_available() else "cpu")
    download(f"{gigaam._URL_DIR}/{MODEL}.ckpt",
             os.path.join(gigaam._CACHE_DIR, MODEL + ".ckpt"), send)
    # Half precision only where it's fast: on a CPU it is slower, and less accurate.
    model = gigaam.load_model(MODEL, device=device, fp16_encoder=device == "cuda")
    embedding = getattr(model, "language_embedding", None)
    return model, {"ok": True, "device": device,
                   "languages": list(getattr(embedding, "languages", ()))}


def transcribe(model, request):
    result = model.transcribe_longform(request["input"], word_timestamps=True,
                                       language=request.get("language") or None)
    result = result["e2e"] if isinstance(result, dict) else result
    segments = [{"start": round(float(s.start), 3), "end": round(float(s.end), 3),
                 "text": s.text.strip(),
                 "words": [[w.text, round(float(w.start), 3), round(float(w.end), 3)]
                           for w in s.words or []]}
                for s in result.segments if s.text.strip()]
    with open(request["output"], "w", encoding="utf-8") as f:
        json.dump(segments, f, ensure_ascii=False)
    return {"ok": True, "segments": len(segments),
            "seconds": segments[-1]["end"] if segments else 0.0}


def main() -> None:
    # The protocol gets the real stdout to itself; anything the libraries print (progress
    # bars, notices) is sent to stderr instead, where it can't corrupt a reply.
    sys.stdin.reconfigure(encoding="utf-8")   # requests are UTF-8 whatever the locale
    replies = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr

    def send(message):
        replies.write(json.dumps(message) + "\n")

    model = None
    for line in sys.stdin:
        if not line.strip():
            continue
        request = json.loads(line)
        command = request.get("cmd")
        try:
            if command == "load":
                model, reply = load(request, send)
            elif command == "transcribe":
                if model is None:
                    raise RuntimeError("load the model first")
                reply = transcribe(model, request)
            elif command == "quit":
                send({"ok": True})
                break
            else:
                raise ValueError(f"unknown command {command!r}")
        except Exception as e:
            traceback.print_exc()                 # the full story goes to the worker's log
            reply = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        send(reply)


if __name__ == "__main__":
    main()
