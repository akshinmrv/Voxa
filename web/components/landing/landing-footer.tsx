import { useTranslations } from "next-intl";
import { SITE } from "@/lib/site";
import { LocaleLinks, VoxaMark } from "./landing-header";

export function LandingFooter() {
  const t = useTranslations("Landing.footer");

  const links = [
    { href: SITE.repo, label: t("source") },
    { href: `${SITE.repo}/releases`, label: t("releases") },
    { href: `${SITE.repo}#readme`, label: t("docs") },
    { href: "https://pypi.org/project/voxa-dub/", label: t("pypi") },
    { href: `${SITE.repo}/blob/main/LICENSE`, label: t("licence") },
    { href: SITE.author.github, label: t("author") },
  ];

  return (
    <footer className="lp-footer">
      <div className="lp-container lp-footer__row">
        <div>
          <a href="#top" className="lp-wordmark" aria-label={SITE.name}>
            <VoxaMark />
            <span>{SITE.name}</span>
          </a>
          <p className="lp-footer__statement">{t("statement")}</p>
        </div>
        <div className="lp-footer__end">
          <ul className="lp-footer__links" aria-label={t("links")}>
            {links.map((link) => (
              <li key={link.href}>
                <a href={link.href} target="_blank" rel="noopener noreferrer">
                  {link.label}
                </a>
              </li>
            ))}
          </ul>
          <LocaleLinks />
        </div>
      </div>
    </footer>
  );
}
