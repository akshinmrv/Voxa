"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { forgetUpload, uploadFile, type UploadProgress } from "./upload";

export type UploadState =
  | { status: "waiting" }
  | { status: "uploading"; progress: UploadProgress }
  | { status: "done"; fileId: string }
  | { status: "failed"; error: string };

type Entry = {
  file: File;
  state: UploadState;
  controller?: AbortController;
  waiters: { resolve: (id: string) => void; reject: (e: Error) => void }[];
};

const NONE: Record<string, UploadState> = {};

/** The uploads of the chosen videos, one after another, outside React's state. */
class UploadQueue {
  private entries = new Map<string, Entry>();
  private listeners = new Set<() => void>();
  private snapshot: Record<string, UploadState> = NONE;

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  getSnapshot = () => this.snapshot;

  private publish() {
    const next: Record<string, UploadState> = {};
    for (const [key, entry] of this.entries) next[key] = entry.state;
    this.snapshot = next;
    this.listeners.forEach((listener) => listener());
  }

  private halt(entry: Entry) {
    entry.controller?.abort();
    entry.controller = undefined;
  }

  /** The list changed: new videos wait their turn, removed ones stop and are forgotten. */
  sync(files: Map<string, File>) {
    for (const [key, entry] of this.entries) {
      if (files.has(key)) continue;
      this.halt(entry);
      entry.waiters.splice(0).forEach((w) => w.reject(new DOMException("Removed", "AbortError")));
      this.entries.delete(key);
      if (entry.state.status !== "done") void forgetUpload(entry.file);
    }
    for (const [key, file] of files) {
      if (!this.entries.has(key))
        this.entries.set(key, { file, state: { status: "waiting" }, waiters: [] });
    }
    this.publish();
    this.pump();
  }

  /** The page is going: uploads stop, and go on from their chunks when chosen again. */
  stop() {
    for (const entry of this.entries.values()) {
      this.halt(entry);
      if (entry.state.status === "uploading") entry.state = { status: "waiting" };
    }
  }

  wait(key: string, again: boolean): Promise<string> {
    const entry = this.entries.get(key);
    if (!entry) return Promise.reject(new Error("That video isn't on the list"));
    if (entry.state.status === "done" && !again) return Promise.resolve(entry.state.fileId);
    if (again || entry.state.status === "failed") {
      this.halt(entry);
      entry.state = { status: "waiting" };
    }
    const promise = new Promise<string>((resolve, reject) =>
      entry.waiters.push({ resolve, reject }),
    );
    this.publish();
    this.pump();
    return promise;
  }

  private pump() {
    const all = [...this.entries.values()];
    if (all.some((e) => e.state.status === "uploading")) return;
    const entry = all.find((e) => e.state.status === "waiting");
    if (!entry) return;
    const controller = new AbortController();
    entry.controller = controller;
    entry.state = {
      status: "uploading",
      progress: { sent: 0, total: entry.file.size, rate: null, eta: null },
    };
    this.publish();
    const current = () => entry.controller === controller;
    uploadFile(entry.file, {
      signal: controller.signal,
      onProgress: (progress) => {
        if (!current()) return;
        entry.state = { status: "uploading", progress };
        this.publish();
      },
    }).then(
      ({ fileId }) => {
        if (!current()) return;
        entry.controller = undefined;
        entry.state = { status: "done", fileId };
        entry.waiters.splice(0).forEach((w) => w.resolve(fileId));
        this.publish();
        this.pump();
      },
      (error: Error) => {
        if (!current() || error.name === "AbortError") return;
        entry.controller = undefined;
        entry.state = { status: "failed", error: error.message };
        entry.waiters.splice(0).forEach((w) => w.reject(error));
        this.publish();
        this.pump();
      },
    );
  }
}

/**
 * The chosen videos, sent to the server as soon as they are chosen, one after another (each
 * in parallel chunks), so a dub can start the moment it's asked for. `wait` gives a video's
 * fileId once it's in, sending it again if it failed; with `again`, it sends it anew (the
 * server lost it: it restarted after the upload). A video taken off the list stops, and what
 * the server had of it goes.
 */
export function useUploads(files: File[], keyOf: (file: File) => string) {
  const [queue] = useState(() => new UploadQueue());
  const states = useSyncExternalStore(queue.subscribe, queue.getSnapshot, () => NONE);

  useEffect(() => {
    queue.sync(new Map(files.map((f) => [keyOf(f), f])));
  }, [queue, files, keyOf]);
  useEffect(() => () => queue.stop(), [queue]);

  const wait = useCallback(
    (file: File, again = false) => queue.wait(keyOf(file), again),
    [queue, keyOf],
  );
  return { states, wait };
}
