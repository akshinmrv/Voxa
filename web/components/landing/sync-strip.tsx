"use client";

import { useEffect, useRef } from "react";

/** Bars of the drawing, in CSS pixels. */
const PITCH = 5;
const BAR = 2.5;
/** How far the drawing travels per second. */
const SPEED = 34;
/** Length of the repeating track, in bars. */
const TRACK = 640;

/** A small seeded generator, so the drawing is the same on every visit (and on the server's first paint). */
function rng(seed: number) {
  let a = seed;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * The track: spoken lines with pauses between them. Each original line has a dubbed line that
 * starts on the same bar (Voxa's rule) and ends before the next line begins.
 */
function buildTrack() {
  const r = rng(7);
  const top = new Float32Array(TRACK);
  const bottom = new Float32Array(TRACK);
  const starts: number[] = [];
  let g = 4;
  while (g < TRACK - 30) {
    const len = 16 + Math.floor(r() * 26);
    const pause = 6 + Math.floor(r() * 10);
    const end = Math.min(g + len, TRACK - 6);
    const dubLen = Math.max(8, Math.min(end - g + pause - 3, Math.round((end - g) * (0.82 + r() * 0.3))));
    starts.push(g);
    for (let k = g; k < end; k++) {
      const p = (k - g) / (end - g);
      top[k] = Math.pow(Math.sin(Math.PI * p), 0.55) * (0.35 + 0.65 * r());
    }
    for (let k = g; k < g + dubLen && k < TRACK; k++) {
      const p = (k - g) / dubLen;
      bottom[k] = Math.pow(Math.sin(Math.PI * p), 0.55) * (0.35 + 0.65 * r());
    }
    g = end + pause;
  }
  return { top, bottom, starts };
}

/**
 * The hero's live drawing: an original waveform above, its dub below, scrolling past a playhead.
 * A hairline joins each original line to its dubbed line, because they start on the same moment.
 * It draws on every animation frame (so at the screen's own refresh rate), stops while off screen
 * or in a background tab, and holds one still frame under prefers-reduced-motion.
 */
export function SyncStrip({ label, original, dub }: { label: string; original?: string; dub?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;

    const css = getComputedStyle(canvas);
    const color = (name: string, fallback: string) => css.getPropertyValue(name).trim() || fallback;
    const C = {
      top: color("--strip-top", "#c9ced8"),
      bottom: color("--strip-bottom", "#38bdf8"),
      anchor: color("--strip-anchor", "rgba(56,189,248,.35)"),
      head: color("--strip-head", "rgba(255,255,255,.5)"),
    };
    const { top, bottom, starts } = buildTrack();
    const startSet = new Set(starts);
    const still = matchMedia("(prefers-reduced-motion: reduce)");

    let w = 0;
    let h = 0;
    let offset = 0;
    let last = 0;
    let frame = 0;
    let onScreen = true;

    function resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = canvas!.getBoundingClientRect();
      w = rect.width;
      h = rect.height;
      canvas!.width = Math.round(w * dpr);
      canvas!.height = Math.round(h * dpr);
      ctx!.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function bar(x: number, y: number, height: number) {
      if (height < 1) return;
      ctx!.beginPath();
      ctx!.roundRect(x, y, BAR, height, BAR / 2);
      ctx!.fill();
    }

    function draw() {
      ctx!.clearRect(0, 0, w, h);
      const cy = h / 2;
      const gap = 5;
      const amp = (cy - 14) * 0.78;
      const head = w / 2;
      const first = Math.floor(offset / PITCH);
      const count = Math.ceil(w / PITCH) + 2;
      for (let n = 0; n < count; n++) {
        const g = first + n;
        const i = ((g % TRACK) + TRACK) % TRACK;
        const x = g * PITCH - offset;
        const played = x < head;
        if (startSet.has(i)) {
          // The anchor: original and dub start here, together.
          const near = Math.max(0, 1 - Math.abs(x - head) / 90);
          ctx!.globalAlpha = 0.16 + 0.7 * near;
          ctx!.fillStyle = C.anchor;
          ctx!.fillRect(x + BAR / 2 - 0.5, cy - amp - 4, 1, amp * 2 + 8);
        }
        ctx!.globalAlpha = played ? 1 : 0.38;
        ctx!.fillStyle = C.top;
        const a = top[i] * amp;
        bar(x, cy - gap / 2 - a, a);
        ctx!.fillStyle = C.bottom;
        const b = bottom[i] * amp;
        bar(x, cy + gap / 2, b);
      }
      ctx!.globalAlpha = 1;
      const grad = ctx!.createLinearGradient(0, 0, 0, h);
      grad.addColorStop(0, "transparent");
      grad.addColorStop(0.5, C.head);
      grad.addColorStop(1, "transparent");
      ctx!.fillStyle = grad;
      ctx!.fillRect(head - 0.5, 0, 1, h);
    }

    function tick(t: number) {
      const dt = last ? Math.min(t - last, 50) : 0;
      last = t;
      offset = (offset + (SPEED * dt) / 1000) % (TRACK * PITCH);
      draw();
      frame = requestAnimationFrame(tick);
    }

    function start() {
      if (frame || still.matches || !onScreen || document.hidden) return;
      last = 0;
      frame = requestAnimationFrame(tick);
    }
    function stop() {
      if (frame) cancelAnimationFrame(frame);
      frame = 0;
    }

    resize();
    offset = PITCH * 40;
    draw();

    const ro = new ResizeObserver(() => {
      resize();
      draw();
    });
    ro.observe(canvas);
    const io = new IntersectionObserver(([entry]) => {
      onScreen = entry.isIntersecting;
      if (onScreen) start();
      else stop();
    });
    io.observe(canvas);
    const onVisibility = () => (document.hidden ? stop() : start());
    document.addEventListener("visibilitychange", onVisibility);
    const onMotion = () => (still.matches ? (stop(), draw()) : start());
    still.addEventListener("change", onMotion);
    start();

    return () => {
      stop();
      ro.disconnect();
      io.disconnect();
      document.removeEventListener("visibilitychange", onVisibility);
      still.removeEventListener("change", onMotion);
    };
  }, []);

  return (
    <div className="lp-strip" role="img" aria-label={label}>
      <canvas ref={ref} aria-hidden="true" />
      {original && dub ? (
        <div className="lp-strip__labels" aria-hidden="true">
          <span>{original}</span>
          <span>{dub}</span>
        </div>
      ) : null}
    </div>
  );
}
