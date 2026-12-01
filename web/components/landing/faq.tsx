import { useTranslations } from "next-intl";
import { Plus } from "lucide-react";

export function Faq() {
  const t = useTranslations("Landing.faq");
  const items = t.raw("items") as { q: string; a: string }[];

  return (
    <section id="faq" className="lp-section--l" aria-labelledby="faq-title">
      <div className="lp-container lp-grid lp-faq">
        <h2 id="faq-title">{t("title")}</h2>
        <div className="lp-faq__list">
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
