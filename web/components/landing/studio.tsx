import { useLocale, useTranslations } from "next-intl";
import { screen, type ScreenName } from "./screens";
import { Showcase, type Shot } from "./showcase";
import { Lines } from "./lines";

const SHOTS: ScreenName[] = ["dub", "studio", "voices", "engines"];

/** The real Voxa Studio, shown large: a finished dub, a new one, the voices, the engines. */
export function Studio() {
  const t = useTranslations("Landing.showcase");
  const locale = useLocale();

  const shots: Shot[] = SHOTS.map((id) => ({
    id,
    tab: t(`tabs.${id}`),
    caption: t(`captions.${id}`),
    alt: t(`alts.${id}`),
    ...screen(id, locale),
  }));

  return (
    <section id="studio" className="lp-section" aria-labelledby="studio-title">
      <div className="lp-container">
        <div className="lp-head">
          <h2 id="studio-title" className="lp-gradient">
            <Lines text={t("title")} />
          </h2>
          <p>{t("lead")}</p>
        </div>
        <Showcase shots={shots} label={t("title")} />
      </div>
    </section>
  );
}
