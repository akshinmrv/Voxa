import { useLocale, useTranslations } from "next-intl";
import { Download } from "lucide-react";
import { DOWNLOAD_PATH } from "@/lib/site";
import { screen } from "./screens";

export function Hero() {
  const t = useTranslations("Landing.hero");
  const shot = screen("dub", useLocale());

  return (
    <section className="lp-hero" aria-labelledby="hero-title">
      <div className="lp-container lp-grid">
        <h1 id="hero-title" className="lp-settle">
          {t("title")}
        </h1>
        <div className="lp-hero__counter lp-settle">
          <p className="lead">{t("lead")}</p>
          <div className="lp-actions">
            <a className="lp-btn lp-btn--primary" href={DOWNLOAD_PATH}>
              <Download aria-hidden />
              {t("download")}
            </a>
            <a className="lp-btn lp-btn--secondary" href="#install">
              {t("other")}
            </a>
          </div>
          <p className="meta">{t("facts")}</p>
          <p className="meta">{t("free")}</p>
        </div>
        <figure className="lp-hero__shot">
          <div className="lp-shot lp-shot--hero" data-slot="hero" data-kind="product" data-alt={t("shotAlt")}>
            {/* eslint-disable-next-line @next/next/no-img-element -- pre-sized WebP captures with their own srcset */}
            <img
              src={shot.src}
              srcSet={shot.srcSet}
              sizes="(min-width: 60rem) 60vw, 100vw"
              width={shot.width}
              height={shot.height}
              alt={t("shotAlt")}
              fetchPriority="high"
              decoding="async"
            />
          </div>
        </figure>
      </div>
    </section>
  );
}
