import { API_BASE } from "./config";

/**
 * A video sent to `voxa serve` in chunks (audit F-07): several at once, each checked by its
 * sha256 where the browser can hash, each retried on its own, and the whole resumable. The
 * session id is kept in localStorage under the file's name, size and date, so choosing the
 * same file again after a reload (or a dropped connection, or a restart of the server) sends
 * only the chunks the server hasn't got.
 */

export type UploadProgress = {
  sent: number;
  total: number;
  /** Bytes a second over the last few seconds; null until there is enough to tell. */
  rate: number | null;
  /** Seconds left at that rate; null until there is a rate. */
  eta: number | null;
};

export type UploadedFile = { fileId: string; fileName: string; size: number };

type Session = {
  uploadId: string;
  size: number;
  chunkSize: number;
  chunks: number;
  received: number[];
};

/** Chunks in flight at once. Over a long link one stream can't fill it; a few can. */
export const PARALLEL = 4;
const ATTEMPTS = 5;
const RATE_WINDOW_MS = 5000;

export class UploadError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

const storeKey = (file: File) => `voxa-upload:${file.name}:${file.size}:${file.lastModified}`;

function remembered(file: File): string | null {
  try {
    return window.localStorage.getItem(storeKey(file));
  } catch {
    return null;
  }
}

function remember(file: File, id: string | null) {
  try {
    if (id) window.localStorage.setItem(storeKey(file), id);
    else window.localStorage.removeItem(storeKey(file));
  } catch {
    /* not kept: a reload starts this upload over */
  }
}

async function detail(res: Response): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body?.detail === "string") return body.detail;
  } catch {
    /* not JSON */
  }
  return `${res.status} ${res.statusText}`;
}

async function call<T>(path: string, init: RequestInit, signal: AbortSignal): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { ...init, signal });
  if (!res.ok) throw new UploadError(await detail(res), res.status);
  return res.json() as Promise<T>;
}

async function sha256(blob: Blob): Promise<string | null> {
  // Only a secure context (https, or localhost) has crypto.subtle; elsewhere the server takes
  // the chunk on its length alone, and TCP's own checks.
  const subtle = globalThis.crypto?.subtle;
  if (!subtle) return null;
  const digest = await subtle.digest("SHA-256", await blob.arrayBuffer());
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** One chunk by XHR, which, unlike fetch, says how much of a request body has gone. */
function sendChunk(
  url: string,
  body: Blob,
  hash: string | null,
  signal: AbortSignal,
  onSent: (bytes: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url);
    if (hash) xhr.setRequestHeader("X-Chunk-Sha256", hash);
    xhr.upload.onprogress = (e) => onSent(e.loaded);
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) return resolve();
      let message = `${xhr.status} ${xhr.statusText}`;
      try {
        const parsed = JSON.parse(xhr.responseText);
        if (typeof parsed?.detail === "string") message = parsed.detail;
      } catch {
        /* not JSON */
      }
      reject(new UploadError(message, xhr.status));
    };
    xhr.onerror = () => reject(new UploadError("The connection dropped", 0));
    xhr.ontimeout = xhr.onerror;
    const abort = () => xhr.abort();
    xhr.onabort = () => reject(new DOMException("Aborted", "AbortError"));
    signal.addEventListener("abort", abort, { once: true });
    xhr.onloadend = () => signal.removeEventListener("abort", abort);
    xhr.send(body);
  });
}

const sleep = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener(
      "abort",
      () => {
        clearTimeout(timer);
        reject(new DOMException("Aborted", "AbortError"));
      },
      { once: true },
    );
  });

/** Worth another try: the connection, a timeout, the server busy or briefly away. */
/** A chunk that came short or changed on the way (400, "send it again") is sent again too. */
function retryable(e: unknown): boolean {
  if (!(e instanceof UploadError)) return false;
  if (e.status === 0 || e.status === 408 || e.status === 429 || e.status >= 500) return true;
  return e.status === 400 && /send it again/.test(e.message);
}

async function session(file: File, signal: AbortSignal): Promise<Session> {
  const id = remembered(file);
  if (id) {
    try {
      const known = await call<Session>(`/api/uploads/${id}`, {}, signal);
      if (known.size === file.size) return known;
    } catch (e) {
      if (!(e instanceof UploadError) || e.status !== 404) throw e;
    }
  }
  const made = await call<Session>(
    "/api/uploads",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fileName: file.name, size: file.size }),
    },
    signal,
  );
  remember(file, made.uploadId);
  return made;
}

/**
 * Send `file`, calling `onProgress` as it goes, and resolve to the fileId a job takes.
 * Rejects with an AbortError when `signal` aborts, an UploadError when the server refuses it.
 */
export async function uploadFile(
  file: File,
  {
    signal,
    onProgress,
    parallel = PARALLEL,
  }: { signal: AbortSignal; onProgress?: (p: UploadProgress) => void; parallel?: number },
): Promise<UploadedFile> {
  const s = await session(file, signal);
  const have = new Set(s.received);
  const todo = Array.from({ length: s.chunks }, (_, n) => n).filter((n) => !have.has(n));
  const length = (n: number) => Math.min(s.chunkSize, s.size - n * s.chunkSize);

  let done = s.received.reduce((sum, n) => sum + length(n), 0);
  const inFlight = new Map<number, number>();
  const samples: { at: number; sent: number }[] = [];
  const report = () => {
    let sent = done;
    for (const bytes of inFlight.values()) sent += bytes;
    const now = performance.now();
    samples.push({ at: now, sent });
    while (samples.length > 2 && now - samples[0].at > RATE_WINDOW_MS) samples.shift();
    const first = samples[0];
    const span = (now - first.at) / 1000;
    const rate = span >= 1 ? (sent - first.sent) / span : null;
    onProgress?.({
      sent,
      total: s.size,
      rate,
      eta: rate && rate > 0 ? (s.size - sent) / rate : null,
    });
  };
  report();

  const worker = async () => {
    for (let n = todo.shift(); n !== undefined; n = todo.shift()) {
      const body = file.slice(n * s.chunkSize, n * s.chunkSize + length(n));
      const hash = await sha256(body);
      for (let attempt = 1; ; attempt++) {
        try {
          await sendChunk(`${API_BASE}/api/uploads/${s.uploadId}/${n}`, body, hash, signal, (b) => {
            inFlight.set(n, b);
            report();
          });
          break;
        } catch (e) {
          inFlight.delete(n);
          if (attempt >= ATTEMPTS || !retryable(e)) throw e;
          await sleep(1000 * 2 ** (attempt - 1), signal);
        }
      }
      inFlight.delete(n);
      done += length(n);
      report();
    }
  };
  await Promise.all(Array.from({ length: Math.min(parallel, todo.length || 1) }, worker));

  for (let attempt = 1; ; attempt++) {
    try {
      const finished = await call<UploadedFile>(
        `/api/uploads/${s.uploadId}/complete`,
        { method: "POST" },
        signal,
      );
      remember(file, null);
      return finished;
    } catch (e) {
      if (attempt >= ATTEMPTS || !retryable(e)) throw e;
      await sleep(1000 * 2 ** (attempt - 1), signal);
    }
  }
}

/** Let the server drop what it has of an upload no one will finish. */
export async function forgetUpload(file: File): Promise<void> {
  const id = remembered(file);
  remember(file, null);
  if (!id) return;
  try {
    await fetch(`${API_BASE}/api/uploads/${id}`, { method: "DELETE" });
  } catch {
    /* the server prunes it a day later */
  }
}
