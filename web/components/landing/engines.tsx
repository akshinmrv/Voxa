import { useTranslations } from "next-intl";
import { ShieldCheck } from "lucide-react";
import { Lines } from "./lines";

type Row = { stage: string; default: string; options: string };

export function Engines() {
  const t = useTranslations("Landing.engines");
  const rows = t.raw("rows") as Row[];
  const privacy = t.raw("privacy") as string[];

  return (
    <section id="engines" className="lp-section" aria-labelledby="engines-title">
      <span id="models" />
      <div className="lp-container">
        <div className="lp-head">
          <h2 id="engines-title" className="lp-gradient">
            <Lines text={t("title")} />
          </h2>
          <p>{t("lead")}</p>
        </div>

        <div className="lp-engines">
          <div className="lp-panel">
            <table className="lp-table">
              <thead>
                <tr>
                  <th scope="col">{t("cols.stage")}</th>
                  <th scope="col">{t("cols.default")}</th>
                  <th scope="col">{t("cols.options")}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.stage}>
                    <th scope="row">{row.stage}</th>
                    <td>{row.default}</td>
                    <td>{row.options}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="lp-panel lp-privacy">
            <h3>{t("privacyTitle")}</h3>
            <ul>
              {privacy.map((line) => (
                <li key={line}>
                  <ShieldCheck aria-hidden />
                  <span>{line}</span>
                </li>
              ))}
            </ul>
            <p className="lp-meta">{t("offline")}</p>
          </div>
        </div>
      </div>
    </section>
  );
}
