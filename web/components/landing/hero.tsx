import { useTranslations } from "next-intl";
import { ChevronRight, Download } from "lucide-react";
import { DOWNLOAD_PATH, SITE } from "@/lib/site";
import { SyncStrip } from "./sync-strip";

export function Hero() {
  const t = useTranslations("Landing.hero");

  return (
    <section className="lp-hero" aria-labelledby="hero-title">
      <div className="lp-container lp-hero__inner">
        <a className="lp-badge" href={`${SITE.repo}/releases/latest`} target="_blank" rel="noopener noreferrer">
          {t("badge")}
          <span>
            {t("badgeLink")}
            <ChevronRight aria-hidden />
          </span>
        </a>
        <h1 id="hero-title">
          <span className="lp-gradient">{t("title1").replace(/\.$/, "")}</span>
          <span className="lp-gradient lp-gradient--sync">{t("title2").replace(/\.$/, "")}</span>
        </h1>
        <p className="lp-hero__lead">{t("lead")}</p>
        <div className="lp-actions">
          <a className="lp-btn lp-btn--primary" href={DOWNLOAD_PATH}>
            <Download aria-hidden />
            {t("download")}
          </a>
          <a className="lp-btn lp-btn--glass" href="#install">
            {t("other")}
          </a>
        </div>
        <p className="lp-meta lp-hero__facts">{t("facts")}</p>
      </div>
      <SyncStrip label={t("stripLabel")} original={t("original")} dub={t("dub")} />
    </section>
  );
}
