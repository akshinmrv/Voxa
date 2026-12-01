import { ImageResponse } from "next/og";

// Rendered once at build time, which `output: export` (the bundled console) requires.
export const dynamic = "force-static";

export const size = { width: 1200, height: 630 };
export const contentType = "image/png";
export const alt = "Voxa: every line lands where it was spoken. Free, open-source video dubbing on your own computer.";

// The landing's Midnight colours, as hex (ImageResponse takes no oklch): paper, ink, ink-2, ink-3,
// rule and the brand's Signal Cyan.
const PAPER = "#02071d";
const INK = "#e7f0f9";
const INK_2 = "#bddcf7";
const INK_3 = "#98a9c1";
const RULE = "#1c2a48";
const SIGNAL = "#38bdf8";

// Branded social-share card (auto-wired into OpenGraph + Twitter via metadataBase).
export default function OpengraphImage() {
  const bars = [0.4, 0.75, 1, 0.55, 0.35];
  // Six lines pinned where they were spoken: the landing's drawing, reduced to one lane.
  const clips = [
    [2, 14],
    [18, 30],
    [36, 47],
    [52, 66],
    [70, 80],
    [85, 95],
  ];
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          background: PAPER,
          padding: 72,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 7, height: 56 }}>
            {bars.map((h, i) => (
              <div key={i} style={{ width: 10, height: `${h * 100}%`, background: SIGNAL, borderRadius: 5 }} />
            ))}
          </div>
          <div style={{ fontSize: 52, color: INK, letterSpacing: -1 }}>Voxa</div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
          <div style={{ fontSize: 76, fontWeight: 300, color: INK, letterSpacing: -2, lineHeight: 1.05, maxWidth: 1000 }}>
            Every line lands where it was spoken.
          </div>
          <div style={{ fontSize: 32, color: INK_2 }}>
            Free, open-source video dubbing on your own computer.
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
          <div style={{ display: "flex", position: "relative", height: 18, borderTop: `1px solid ${RULE}` }}>
            {clips.map(([s, e]) => (
              <div
                key={s}
                style={{
                  position: "absolute",
                  top: 6,
                  left: `${(s / 100) * 100}%`,
                  width: `${((e - s) / 100) * 100}%`,
                  height: 12,
                  background: SIGNAL,
                }}
              />
            ))}
          </div>
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 26, color: INK_3 }}>
            <span>MIT licence, Windows, macOS and Linux</span>
            <span>voxa.servoogle.com</span>
          </div>
        </div>
      </div>
    ),
    { ...size },
  );
}
