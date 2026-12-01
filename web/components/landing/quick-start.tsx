import { useTranslations } from "next-intl";
import { SITE } from "@/lib/site";

const USAGE_DOC = `${SITE.repo}/blob/main/docs/USAGE.md`;

export function QuickStart() {
  const t = useTranslations("Landing.cli");
  const rows = t.raw("rows") as { command: string; what: string }[];

  return (
    <section id="cli" className="lp-section" aria-labelledby="cli-title">
      <div className="lp-container">
        <div className="lp-head lp-head--split">
          <h2 id="cli-title">{t("title")}</h2>
          <p className="lead">{t("lead")}</p>
        </div>
        <ul className="lp-index">
          {rows.map((row) => (
            <li key={row.command}>
              <code>{row.command}</code>
              <span>{row.what}</span>
            </li>
          ))}
        </ul>
        <p className="lp-more">
          <a className="lp-link" href={USAGE_DOC} target="_blank" rel="noopener noreferrer">
            {t("usage")}
          </a>
        </p>
      </div>
    </section>
  );
}
