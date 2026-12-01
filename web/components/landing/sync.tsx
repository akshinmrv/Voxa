import { useTranslations } from "next-intl";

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

/** End to end: each clip keeps its pause but starts late by every overrun before it. */
const STACKED = (() => {
  let lag = 0;
  return ORIGINAL.map(([s, e]) => {
    const start = s + lag;
    const length = (e - s) * LONGER;
    lag += length - (e - s);
    return [start, start + length] as [number, number];
  });
})();

/** Voxa: each clip starts where its line started and ends before the next one begins. */
const VOXA = ORIGINAL.map(([s, e], i) => {
  const next = ORIGINAL[i + 1]?.[0] ?? SPAN;
  return [s, Math.min(s + (e - s) * 1.04, next - 1.5)] as [number, number];
});

function Lane({ label, clips, kind }: { label: string; clips: [number, number][]; kind: string }) {
  return (
    <div className="lp-lane">
      <span className={kind === "voxa" ? "lp-lane__label lp-lane__label--voxa" : "lp-lane__label"}>
        {label}
      </span>
      <svg viewBox={`0 0 ${SPAN} 28`} preserveAspectRatio="none" aria-hidden="true" focusable="false">
        {ORIGINAL.map(([s]) => (
          <line key={s} className="guide" x1={s} x2={s} y1={0} y2={28} vectorEffect="non-scaling-stroke" />
        ))}
        {clips.map(([s, e]) => (
          <rect key={s} className={`clip clip--${kind}`} x={s} y={6} width={e - s} height={16} />
        ))}
      </svg>
    </div>
  );
}

export function Sync() {
  const t = useTranslations("Landing.sync");
  const rules = t.raw("rules") as { title: string; body: string }[];

  return (
    <section id="sync" className="lp-section--l" aria-labelledby="sync-title">
      <span id="how-it-works" />
      <div className="lp-container">
        <div className="lp-head lp-head--split">
          <h2 id="sync-title">{t("title")}</h2>
          <p className="lead">{t("lead")}</p>
        </div>

        <div className="lp-diagram diagram" role="img" aria-label={t("diagramLabel")}>
          <Lane label={t("tracks.original")} clips={ORIGINAL} kind="original" />
          <Lane label={t("tracks.stacked")} clips={STACKED} kind="stacked" />
          <Lane label={t("tracks.voxa")} clips={VOXA} kind="voxa" />
        </div>

        <div className="lp-grid lp-sync__body">
          <div className="lp-figure">
            <p className="lp-figure__value">{t("figure")}</p>
            <p className="lp-figure__text">{t("figureText")}</p>
          </div>
          <ol className="lp-rules">
            {rules.map((rule) => (
              <li key={rule.title}>
                <h3>{rule.title}</h3>
                <p>{rule.body}</p>
              </li>
            ))}
          </ol>
        </div>
      </div>
    </section>
  );
}
