import { useTranslations } from "next-intl";
import { Plus } from "lucide-react";
import { Lines } from "./lines";

export function Faq() {
  const t = useTranslations("Landing.faq");
  const items = t.raw("items") as { q: string; a: string }[];

  return (
    <section id="faq" className="lp-section" aria-labelledby="faq-title">
      <div className="lp-container">
        <div className="lp-head">
          <h2 id="faq-title" className="lp-gradient">
            <Lines text={t("title")} />
          </h2>
        </div>
        <div className="lp-faq">
          {items.map((item) => (
            <details key={item.q}>
              <summary>
                {item.q}
                <Plus aria-hidden />
              </summary>
              <p>{item.a}</p>
            </details>
          ))}
        </div>
      </div>
    </section>
  );
}
