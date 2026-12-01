import { useTranslations } from "next-intl";
import { Lines } from "./lines";

type Vars = Record<string, string | number>;

/** Deterministic bar heights for the small waveforms (0–1). */
const WAVE = [0.3, 0.55, 0.8, 0.45, 0.95, 0.6, 0.35, 0.7, 1, 0.5, 0.75, 0.4, 0.85, 0.55, 0.3, 0.65, 0.9, 0.45, 0.6, 0.35, 0.8, 0.5, 0.7, 0.4];

function Bars({ y, height, cls, from = 0, count = WAVE.length, x0 = 60, pitch = 10, mirror = false }: {
  y: number; height: number; cls: string; from?: number; count?: number; x0?: number; pitch?: number; mirror?: boolean;
}) {
  return (
    <>
      {Array.from({ length: count }, (_, k) => {
        const v = WAVE[(k + from) % WAVE.length];
        const h = Math.max(4, v * height);
        return (
          <rect
            key={k}
            className={`${cls} art-bar`}
            style={{ "--d": k } as Vars}
            x={x0 + k * pitch}
            y={mirror ? y : y - h / 2}
            width={5}
            height={h}
            rx={2.5}
          />
        );
      })}
    </>
  );
}

/** Rows of a translation: lines of text as bars, one being corrected. */
function ArtReview() {
  const rows = [200, 170, 230, 150, 210];
  return (
    <svg viewBox="0 0 360 190" aria-hidden="true">
      {rows.map((w, i) => (
        <rect key={i} className={i === 2 ? "art-line art-line--hi" : "art-line"} x={70} y={38 + i * 24} width={w} height={9} rx={4.5} />
      ))}
      <rect className="art-caret" x={304} y={84} width={2} height={18} />
    </svg>
  );
}

/** A ring filling to twenty seconds. */
function ArtPreview() {
  return (
    <svg viewBox="0 0 360 190" aria-hidden="true">
      <circle className="art-ring" cx={180} cy={95} r={48} />
      <circle className="art-ring art-ring--on" cx={180} cy={95} r={48} transform="rotate(-90 180 95)" />
      <text className="art-text" x={180} y={104} textAnchor="middle">
        20 s
      </text>
    </svg>
  );
}

/** Lines, one swapped for a new take. */
function ArtRevoice() {
  return (
    <svg viewBox="0 0 360 190" aria-hidden="true">
      {[0, 1, 2, 3].map((i) => (
        <g key={i}>
          <rect className="art-line" x={60} y={40 + i * 30} width={36} height={10} rx={5} />
          <rect className={i === 1 ? "art-line art-swap" : "art-line"} x={108} y={40 + i * 30} width={190 - i * 18} height={10} rx={5} />
        </g>
      ))}
    </svg>
  );
}

/** One voice above, its clone below. */
function ArtClone() {
  return (
    <svg viewBox="0 0 360 190" aria-hidden="true">
      <Bars y={66} height={56} cls="art-wave" />
      <Bars y={128} height={56} cls="art-wave--cyan" from={3} />
    </svg>
  );
}

/** Two speakers taking turns, each in a voice of their own. */
function ArtSpeakers() {
  return (
    <svg viewBox="0 0 360 190" aria-hidden="true">
      <Bars y={95} height={70} cls="art-wave" count={9} />
      <Bars y={95} height={70} cls="art-wave--two" from={9} count={8} x0={150} />
      <Bars y={95} height={70} cls="art-wave" from={5} count={6} x0={240} />
    </svg>
  );
}

/** Speech lifted out above the music bed. */
function ArtMusic() {
  return (
    <svg viewBox="0 0 360 190" aria-hidden="true">
      <Bars y={64} height={50} cls="art-wave--cyan" from={2} />
      <Bars y={130} height={30} cls="art-wave" from={11} />
    </svg>
  );
}

const ARTS = [ArtReview, ArtPreview, ArtRevoice, ArtClone, ArtSpeakers, ArtMusic];

export function Features() {
  const t = useTranslations("Landing.features");
  const items = t.raw("items") as { title: string; body: string }[];

  return (
    <section id="features" className="lp-section" aria-labelledby="features-title">
      <div className="lp-container">
        <div className="lp-head">
          <h2 id="features-title" className="lp-gradient">
            <Lines text={t("title")} />
          </h2>
          <p>{t("lead")}</p>
        </div>
        <ul className="lp-features">
          {items.map((item, i) => {
            const Art = ARTS[i % ARTS.length];
            return (
              <li key={item.title} className="lp-card">
                <span className="lp-card__num">{String(i + 1).padStart(2, "0")}</span>
                <div className="lp-card__art" data-anim>
                  <Art />
                </div>
                <div className="lp-card__body">
                  <h3>{item.title}</h3>
                  <p>{item.body}</p>
                </div>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
