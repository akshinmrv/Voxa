import { useTranslations } from "next-intl";
import { Download } from "lucide-react";
import { DOWNLOAD_PATH, SITE } from "@/lib/site";
import { GithubIcon } from "@/components/icons/github";
import { SyncStrip } from "./sync-strip";
import { Lines } from "./lines";

export function Close() {
  const t = useTranslations("Landing.close");
  const hero = useTranslations("Landing.hero");
  const install = useTranslations("Landing.install.tabs");

  const chips = [
    { href: DOWNLOAD_PATH, label: install("windows") },
    { href: "#install", label: install("unix") },
    { href: "#install", label: install("pipx") },
    { href: "#install", label: install("docker") },
  ];

  return (
    <section id="start" className="lp-section lp-close" aria-labelledby="start-title">
      <div className="lp-container lp-close__inner">
        <h2 id="start-title" className="lp-gradient">
          <Lines text={t("title")} />
        </h2>
        <p className="lp-hero__lead">{t("lead")}</p>
        <div className="lp-actions">
          <a className="lp-btn lp-btn--primary" href={DOWNLOAD_PATH}>
            <Download aria-hidden />
            {hero("download")}
          </a>
          <a className="lp-btn lp-btn--glass" href={SITE.repo} target="_blank" rel="noopener noreferrer">
            <GithubIcon />
            GitHub
          </a>
        </div>
        <ul className="lp-chips" aria-label={t("other")}>
          {chips.map((chip) => (
            <li key={chip.label}>
              <a href={chip.href}>{chip.label}</a>
            </li>
          ))}
        </ul>
      </div>
      <SyncStrip label={hero("stripLabel")} />
    </section>
  );
}
