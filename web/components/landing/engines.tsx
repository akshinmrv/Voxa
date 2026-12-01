import { useTranslations } from "next-intl";

type Row = { stage: string; default: string; options: string };

export function Engines() {
  const t = useTranslations("Landing.engines");
  const rows = t.raw("rows") as Row[];
  const privacy = t.raw("privacy") as string[];

  return (
    <section id="engines" className="lp-band" aria-labelledby="engines-title">
      <span id="models" />
      <div className="lp-container">
        <div className="lp-head lp-head--split">
          <h2 id="engines-title">{t("title")}</h2>
          <p className="lead">{t("lead")}</p>
        </div>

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

        <div className="lp-grid lp-privacy">
          <h3>{t("privacyTitle")}</h3>
          <div>
            <ul>
              {privacy.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
            <p className="meta">{t("offline")}</p>
          </div>
        </div>
      </div>
    </section>
  );
}
