import { useTranslations } from "next-intl";
import { Lines } from "./lines";

/** Six spoken lines, as [start, end] on a 0–125 timeline (arbitrary units). */
const ORIGINAL: [number, number][] = [
  [2, 14],
  [18, 30],
  [36, 47],
  [52, 66],
  [70, 80],
  [85, 95],
];
const SPAN = 125;
/** A translation runs about a third longer than its line. */
const LONGER = 1.3;

const pct = (v: number) => (v / SPAN) * 100;

/** End to end: each clip keeps its pause but starts late by every overrun before it. */
const STACKED = (() => {
  let lag = 0;
  return ORIGINAL.map(([s, e]) => {
    const length = (e - s) * LONGER;
    const clip = { s, w: length, dx: lag };
    lag += length - (e - s);
    return clip;
  });
})();

/** Voxa: each clip starts where its line started and ends before the next one begins. */
const VOXA = ORIGINAL.map(([s, e], i) => {
  const next = ORIGINAL[i + 1]?.[0] ?? SPAN;
  return { s, w: Math.min((e - s) * 1.04, next - s - 1.5) };
});

type Vars = Record<string, string | number>;

function Lane({ label, kind, children }: { label: string; kind: string; children: React.ReactNode }) {
  return (
    <div className="lp-lane">
      <span className={kind === "voxa" ? "lp-lane__label lp-lane__label--voxa" : "lp-lane__label"}>{label}</span>
      <div className="lp-lane__track">
        {ORIGINAL.map(([s]) => (
          <span key={s} className="lp-tick" style={{ "--s": pct(s) } as Vars} />
        ))}
        {children}
      </div>
    </div>
  );
}

export function Sync() {
  const t = useTranslations("Landing.sync");
  const rules = t.raw("rules") as { title: string; body: string; readout: string }[];

  return (
    <section id="sync" className="lp-section" aria-labelledby="sync-title">
      <span id="how-it-works" />
      <div className="lp-container">
        <div className="lp-head">
          <h2 id="sync-title" className="lp-gradient">
            <Lines text={t("title")} />
          </h2>
          <p>{t("lead")}</p>
        </div>

        <div className="lp-proof">
          <div className="lp-proof__card">
            <span className="lp-proof__label">{t("tracks.stacked")}</span>
            <p className="lp-figure lp-figure--stacked">
              {t("figure")}
              <small>{t("unit")}</small>
            </p>
            <p>{t("figureText")}</p>
          </div>
          <div className="lp-proof__card lp-proof__card--voxa">
            <span className="lp-proof__label">{t("tracks.voxa")}</span>
            <p className="lp-figure">
              <span className="lp-gradient lp-gradient--sync">{t("zero")}</span>
              <small className="lp-gradient lp-gradient--sync">{t("unit")}</small>
            </p>
            <p>{t("zeroText")}</p>
          </div>
        </div>

        <figure className="lp-diagram" data-observe>
          <div className="lp-lanes diagram" role="img" aria-label={t("diagramLabel")}>
            <Lane label={t("tracks.original")} kind="original">
              {ORIGINAL.map(([s, e], i) => (
                <span key={s} className="lp-clip-wrap" style={{ "--i": i } as Vars}>
                  <span className="lp-clip lp-clip--original" style={{ "--s": pct(s), "--w": pct(e - s) } as Vars} />
                </span>
              ))}
            </Lane>
            <Lane label={t("tracks.stacked")} kind="stacked">
              {STACKED.map((c, i) => (
                <span key={c.s} className="lp-clip-wrap lp-clip-wrap--stacked" style={{ "--i": i, "--dx": pct(c.dx) } as Vars}>
                  <span className="lp-clip lp-clip--stacked" style={{ "--s": pct(c.s), "--w": pct(c.w) } as Vars} />
                </span>
              ))}
            </Lane>
            <Lane label={t("tracks.voxa")} kind="voxa">
              {VOXA.map((c, i) => (
                <span key={c.s} className="lp-clip-wrap" style={{ "--i": i } as Vars}>
                  <span className="lp-clip lp-clip--voxa" style={{ "--s": pct(c.s), "--w": pct(c.w) } as Vars} />
                </span>
              ))}
            </Lane>
          </div>
          <figcaption className="lp-meta lp-diagram__caption">{t("caption")}</figcaption>
        </figure>

        <ol className="lp-rules">
          {rules.map((rule) => (
            <li key={rule.title} className="lp-rule">
              <span className="lp-mono">{rule.readout}</span>
              <h3>{rule.title}</h3>
              <p>{rule.body}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
