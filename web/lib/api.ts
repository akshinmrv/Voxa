import { API_BASE } from "./config";
import type {
  CleanResult,
  DoctorReport,
  InstallableEngine,
  JobConfig,
  JobSummary,
  JobTranslation,
  KeysStatus,
  LibraryVoice,
  ProviderTestResult,
  ServiceStatus,
  SettingsPatch,
  StorageReport,
  UpdateStatus,
  VoiceList,
  VoxaOptions,
  VoxaSettings,
} from "./types";

/**
 * Client for the `voxa serve` backend. Every call hits the local API at
 * API_BASE; React Query wraps these with caching, loading, and error state.
 */

async function asJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = body.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function getOptions(): Promise<VoxaOptions> {
  return asJson(await fetch(`${API_BASE}/api/options`));
}

export async function uploadVideo(
  file: File,
): Promise<{ fileId: string; fileName: string; size: number }> {
  const form = new FormData();
  form.append("file", file);
  return asJson(await fetch(`${API_BASE}/api/upload`, { method: "POST", body: form }));
}

export async function createJob(
  source: { fileId?: string; sourceUrl?: string },
  config: JobConfig,
): Promise<{ jobId: string }> {
  return asJson(
    await fetch(`${API_BASE}/api/jobs`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...source, config }),
    }),
  );
}

export async function getJob(id: string): Promise<JobSummary> {
  return asJson(await fetch(`${API_BASE}/api/jobs/${id}`));
}

/** Run a failed or stopped dub again, in place: it picks up where its last run stopped. */
export async function retryJob(id: string): Promise<JobSummary> {
  return asJson(await fetch(`${API_BASE}/api/jobs/${id}/retry`, { method: "POST" }));
}

/** Stop a queued or running dub (it ends as failed, `cancelled`). */
export async function cancelJob(id: string): Promise<JobSummary> {
  return asJson(await fetch(`${API_BASE}/api/jobs/${id}/cancel`, { method: "POST" }));
}

/** Take a dub off the list; with `files`, its video and subtitles go too. */
export async function deleteJob(
  id: string,
  files: boolean,
): Promise<{ deleted: string; removedFiles: string[] }> {
  return asJson(await fetch(`${API_BASE}/api/jobs/${id}?files=${files}`, { method: "DELETE" }));
}

export async function listJobs(): Promise<{ jobs: JobSummary[] }> {
  return asJson(await fetch(`${API_BASE}/api/jobs`));
}

// ── Settings & API keys (P0) ────────────────────────────────────────────────

export async function getTranslation(id: string): Promise<JobTranslation> {
  return asJson(await fetch(`${API_BASE}/api/jobs/${id}/translation`));
}

/** One text per line, in order: only the words change, never the timing. */
export async function putTranslation(id: string, texts: string[]): Promise<JobTranslation> {
  return asJson(
    await fetch(`${API_BASE}/api/jobs/${id}/translation`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ texts }),
    }),
  );
}

/** A new job that dubs the whole video a preview job was cut from, with its settings. */
export async function dubWholeVideo(id: string): Promise<{ jobId: string }> {
  return asJson(await fetch(`${API_BASE}/api/jobs/${id}/full`, { method: "POST" }));
}

/** Voice the job's lines as they are: after a review, or again after changing some. */
export async function voiceJob(id: string): Promise<JobSummary> {
  return asJson(await fetch(`${API_BASE}/api/jobs/${id}/voice`, { method: "POST" }));
}

export async function getVoices(engine: string, lang: string): Promise<VoiceList> {
  const query = new URLSearchParams({ engine, lang });
  return asJson(await fetch(`${API_BASE}/api/voices?${query}`));
}

export async function getVoiceLibrary(): Promise<{ voices: LibraryVoice[] }> {
  return asJson(await fetch(`${API_BASE}/api/voices/library`));
}

export async function addVoice(file: File, name: string): Promise<LibraryVoice> {
  const form = new FormData();
  form.append("file", file);
  form.append("name", name);
  return asJson(await fetch(`${API_BASE}/api/voices/library`, { method: "POST", body: form }));
}

export async function deleteVoice(id: string): Promise<{ voices: LibraryVoice[] }> {
  return asJson(await fetch(`${API_BASE}/api/voices/library/${id}`, { method: "DELETE" }));
}

export const voiceAudioUrl = (id: string) => `${API_BASE}/api/voices/library/${id}/audio`;

/** One voice saying a short line (Edge, Piper), to hear it before choosing it. */
export async function listenToVoice(body: {
  engine: string;
  voice: string;
  lang: string;
  text?: string;
}): Promise<Blob> {
  const res = await fetch(`${API_BASE}/api/voices/listen`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) await asJson(res);
  return res.blob();
}

/** The voices a job speaks with: its own (null: Voxa's choice) and each speaker's. */
export async function putJobVoices(
  id: string,
  body: { voice: string | null; speakers: Record<string, string> },
): Promise<JobSummary> {
  return asJson(
    await fetch(`${API_BASE}/api/jobs/${id}/voices`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  );
}

export async function getSettings(): Promise<VoxaSettings> {
  return asJson(await fetch(`${API_BASE}/api/settings`));
}

export async function updateSettings(patch: SettingsPatch): Promise<VoxaSettings> {
  return asJson(
    await fetch(`${API_BASE}/api/settings`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }),
  );
}

export async function resetSettings(): Promise<VoxaSettings> {
  return asJson(await fetch(`${API_BASE}/api/settings/reset`, { method: "POST" }));
}

export async function getKeys(): Promise<KeysStatus> {
  return asJson(await fetch(`${API_BASE}/api/keys`));
}

/** An LLM provider's key, a speech engine's ("gemini"), or "hf" for the Hugging Face token. */
export async function putKey(provider: string, value: string): Promise<KeysStatus> {
  return asJson(
    await fetch(`${API_BASE}/api/keys/${provider}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ value }),
    }),
  );
}

export async function deleteKey(provider: string): Promise<KeysStatus> {
  return asJson(await fetch(`${API_BASE}/api/keys/${provider}`, { method: "DELETE" }));
}

export async function testProvider(provider: string): Promise<ProviderTestResult> {
  return asJson(await fetch(`${API_BASE}/api/providers/${provider}/test`, { method: "POST" }));
}

// ── Engines installed into environments of their own ──────────────────────────
/**
 * Whether the server answers, and its version (the status bar asks every few seconds).
 * canReveal: it can show a dub's files in a folder for this console (same machine, a
 * desktop; never in a container or from elsewhere).
 */
export async function getHealth(): Promise<{
  status: string;
  version: string;
  canReveal?: boolean;
}> {
  return asJson(await fetch(`${API_BASE}/api/health`, { cache: "no-store" }));
}

/** Show a dub's video or subtitles selected in the file manager, or open its folder. */
export async function revealFile(
  id: string,
  file: "video" | "srt" | "folder",
): Promise<{ shown: string }> {
  return asJson(await fetch(`${API_BASE}/api/jobs/${id}/reveal?file=${file}`, { method: "POST" }));
}

/** What `voxa doctor` says; with online, Google, Edge and Hugging Face are tried too. */
export async function getDoctor(online = false): Promise<DoctorReport> {
  return asJson(await fetch(`${API_BASE}/api/doctor?online=${online}`, { cache: "no-store" }));
}

export async function getStorage(): Promise<StorageReport> {
  return asJson(await fetch(`${API_BASE}/api/storage`, { cache: "no-store" }));
}

/** Remove the dubs that ended more than `days` days ago; with dryRun, only say what would go. */
export async function cleanStorage(days: number, dryRun: boolean): Promise<CleanResult> {
  return asJson(
    await fetch(`${API_BASE}/api/storage/clean`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ olderThanDays: days, dryRun }),
    }),
  );
}

/** Whether Google (when it translates) and Edge (when it speaks) work from here now. */
export async function getServices(
  translator: string,
  tts: string,
  lang: string,
): Promise<{ services: ServiceStatus[] }> {
  const query = new URLSearchParams({ translator, tts, lang });
  return asJson(await fetch(`${API_BASE}/api/services?${query}`));
}

export async function getUpdate(): Promise<UpdateStatus> {
  return asJson(await fetch(`${API_BASE}/api/update`));
}

export async function getEngines(): Promise<{ engines: InstallableEngine[]; dir: string }> {
  return asJson(await fetch(`${API_BASE}/api/engines`));
}

export async function installEngine(id: string): Promise<InstallableEngine> {
  return asJson(await fetch(`${API_BASE}/api/engines/${id}/install`, { method: "POST" }));
}

export async function removeEngine(id: string): Promise<InstallableEngine> {
  return asJson(await fetch(`${API_BASE}/api/engines/${id}`, { method: "DELETE" }));
}

export const jobEventsUrl = (id: string) => `${API_BASE}/api/jobs/${id}/events`;
/** The original video, to play beside the dub or under the lines being checked. */
export const sourceVideoUrl = (id: string) => `${API_BASE}/api/jobs/${id}/source`;

export const resultVideoUrl = (id: string) => `${API_BASE}/api/jobs/${id}/result/video`;
/** The video as a download, not for the player: the dub then counts as downloaded. */
export const resultDownloadUrl = (id: string) => `${resultVideoUrl(id)}?download=1`;
/** Finished dubs as one ZIP: each one's video and subtitles. */
export const resultsZipUrl = (ids: string[]) =>
  `${API_BASE}/api/results.zip?ids=${ids.map(encodeURIComponent).join(",")}`;
/** The subtitles as WebVTT, for the browser's video player. */
export const resultVttUrl = (id: string) => `${API_BASE}/api/jobs/${id}/result/vtt`;
export const resultSrtUrl = (id: string) => `${API_BASE}/api/jobs/${id}/result/srt`;
