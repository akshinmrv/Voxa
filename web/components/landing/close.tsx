import { useLocale, useTranslations } from "next-intl";
import { Download } from "lucide-react";
import { DOWNLOAD_PATH } from "@/lib/site";
import { screen } from "./screens";

export function Close() {
  const t = useTranslations("Landing.close");
  const hero = useTranslations("Landing.hero");
  const shot = screen("engines", useLocale());

  return (
    <section id="start" className="lp-section" aria-labelledby="start-title">
      <div className="lp-container">
        <div className="lp-grid lp-close__head">
          <div>
            <h2 id="start-title">{t("title")}</h2>
            <p className="lead">{t("lead")}</p>
          </div>
          <div className="lp-actions">
            <a className="lp-btn lp-btn--secondary" href={DOWNLOAD_PATH}>
              <Download aria-hidden />
              {hero("download")}
            </a>
            <a className="lp-btn lp-btn--secondary" href="#install">
              {t("other")}
            </a>
          </div>
        </div>
        <figure>
          <div className="lp-shot lp-shot--wide" data-slot="engines" data-kind="product" data-alt={t("shotAlt")}>
            {/* eslint-disable-next-line @next/next/no-img-element -- pre-sized WebP captures with their own srcset */}
            <img
              src={shot.src}
              srcSet={shot.srcSet}
              sizes="(min-width: 90rem) 1312px, 92vw"
              width={shot.width}
              height={shot.height}
              alt={t("shotAlt")}
              loading="lazy"
              decoding="async"
            />
          </div>
          <figcaption className="lp-caption">{t("shot")}</figcaption>
        </figure>
      </div>
    </section>
  );
}
