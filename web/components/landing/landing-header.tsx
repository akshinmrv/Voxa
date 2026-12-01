import { useLocale, useTranslations } from "next-intl";
import { Download, Menu } from "lucide-react";
import { Link } from "@/i18n/navigation";
import { routing } from "@/i18n/routing";
import { DOWNLOAD_PATH, SITE } from "@/lib/site";

/** Each language named in itself, for the switcher's accessible names. */
export const LOCALE_NAMES: Record<string, string> = {
  en: "English",
  az: "Azərbaycanca",
  tr: "Türkçe",
};

/** The Voxa mark: five bars of a waveform, the app icon's shape. */
export function VoxaMark() {
  const bars = [0.4, 0.75, 1, 0.55, 0.35];
  return (
    <svg viewBox="0 0 22 22" aria-hidden="true" focusable="false">
      {bars.map((h, i) => (
        <rect key={i} x={i * 4.5} y={11 - h * 10} width={3} height={h * 20} rx={1.5} />
      ))}
    </svg>
  );
}

export function LocaleLinks() {
  const t = useTranslations("Landing.nav");
  const locale = useLocale();
  return (
    <ul className="lp-locales" aria-label={t("languages")}>
      {routing.locales.map((loc) => (
        <li key={loc}>
          <Link
            href="/"
            locale={loc}
            hrefLang={loc}
            lang={loc}
            aria-label={LOCALE_NAMES[loc]}
            aria-current={loc === locale ? "true" : undefined}
          >
            {loc}
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function LandingHeader() {
  const t = useTranslations("Landing.nav");

  const links = [
    { href: "#sync", label: t("sync") },
    { href: "#studio", label: t("studio") },
    { href: "#engines", label: t("engines") },
    { href: "#install", label: t("install") },
    { href: "#faq", label: t("faq") },
  ];

  return (
    <header className="lp-nav" data-lp-nav>
      <div className="lp-container">
        <nav className="lp-nav__bar" aria-label={t("sections")}>
          <a href="#top" className="lp-wordmark" aria-label={t("home")}>
            <VoxaMark />
            <span>{SITE.name}</span>
          </a>
          <ul className="lp-nav__links">
            {links.map((link) => (
              <li key={link.href}>
                <a href={link.href}>{link.label}</a>
              </li>
            ))}
            <li>
              <a href={SITE.repo} target="_blank" rel="noopener noreferrer">
                {t("github")}
              </a>
            </li>
          </ul>
          <div className="lp-nav__end">
            <LocaleLinks />
            <a className="lp-btn lp-btn--secondary" href={DOWNLOAD_PATH}>
              <Download aria-hidden />
              {t("download")}
            </a>
            <details className="lp-menu">
              <summary>
                <Menu aria-hidden width={18} height={18} />
                {t("menu")}
              </summary>
              <ul>
                {links.map((link) => (
                  <li key={link.href}>
                    <a href={link.href}>{link.label}</a>
                  </li>
                ))}
                <li>
                  <a href={SITE.repo} target="_blank" rel="noopener noreferrer">
                    {t("github")}
                  </a>
                </li>
                <li>
                  <a href={DOWNLOAD_PATH}>{t("download")}</a>
                </li>
                <li className="lp-menu__locales">
                  <LocaleLinks />
                </li>
              </ul>
            </details>
          </div>
        </nav>
      </div>
    </header>
  );
}
