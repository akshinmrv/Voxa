import { useLocale, useTranslations } from "next-intl";
import { screen, type ScreenName } from "./screens";

function Crop({ name, alt, sizes }: { name: ScreenName; alt: string; sizes: string }) {
  const shot = screen(name, useLocale());
  return (
    <div className="lp-tile__crop" data-slot={name} data-kind="product" data-alt={alt}>
      {/* eslint-disable-next-line @next/next/no-img-element -- pre-sized WebP captures with their own srcset */}
      <img
        src={shot.src}
        srcSet={shot.srcSet}
        sizes={sizes}
        width={shot.width}
        height={shot.height}
        alt={alt}
        loading="lazy"
        decoding="async"
      />
    </div>
  );
}

export function Studio() {
  const t = useTranslations("Landing.studio");

  return (
    <section id="studio" className="lp-section" aria-labelledby="studio-title">
      <span id="features" />
      <div className="lp-container">
        <div className="lp-head lp-head--split">
          <h2 id="studio-title">{t("title")}</h2>
          <p className="lead">{t("lead")}</p>
        </div>

        <div className="lp-bento">
          <article className="lp-tile lp-tile--setup">
            <h3>{t("setup.title")}</h3>
            <p>{t("setup.body")}</p>
            <Crop name="studio" alt={t("setup.alt")} sizes="(min-width: 60rem) 60vw, 100vw" />
          </article>

          <article className="lp-tile lp-tile--preview">
            <p className="lp-tile__fig">{t("preview.figure")}</p>
            <h3>{t("preview.title")}</h3>
            <p>{t("preview.body")}</p>
          </article>

          <article className="lp-tile lp-tile--review">
            <h3>{t("review.title")}</h3>
            <p>{t("review.body")}</p>
          </article>

          <article className="lp-tile lp-tile--revoice">
            <h3>{t("revoice.title")}</h3>
            <p>{t("revoice.body")}</p>
            <Crop name="dub" alt="" sizes="(min-width: 60rem) 60vw, 100vw" />
          </article>

          <article className="lp-tile lp-tile--voices">
            <h3>{t("voices.title")}</h3>
            <p>{t("voices.body")}</p>
            <Crop name="voices" alt={t("voices.alt")} sizes="(min-width: 60rem) 60vw, 100vw" />
          </article>
        </div>
      </div>
    </section>
  );
}
