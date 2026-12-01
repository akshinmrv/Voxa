import { Plus_Jakarta_Sans } from "next/font/google";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { landingJsonLd } from "@/lib/structured-data";
import { JsonLd } from "@/components/seo/json-ld";
import { LandingHeader } from "@/components/landing/landing-header";
import { Hero } from "@/components/landing/hero";
import { Studio } from "@/components/landing/studio";
import { Sync } from "@/components/landing/sync";
import { Features } from "@/components/landing/features";
import { Engines } from "@/components/landing/engines";
import { Installation } from "@/components/landing/installation";
import { QuickStart } from "@/components/landing/quick-start";
import { Faq } from "@/components/landing/faq";
import { Close } from "@/components/landing/close";
import { LandingFooter } from "@/components/landing/landing-footer";
import { SmoothScroll } from "@/components/landing/smooth-scroll";
import { InView } from "@/components/landing/in-view";
import "@/components/landing/landing.css";

// The landing's one family, from regular reading text to the heavy heads. latin-ext carries
// Azerbaijani (ə) and Turkish (ş ğ ı). Only this page loads it; landing.css names it by family.
const jakarta = Plus_Jakarta_Sans({
  variable: "--font-jakarta",
  subsets: ["latin", "latin-ext"],
  display: "swap",
});

export default async function LandingPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  setRequestLocale(locale);

  const meta = await getTranslations("Meta");
  const faq = await getTranslations("Landing.faq");
  const jsonLd = landingJsonLd({
    locale,
    description: meta("description"),
    faq: faq.raw("items") as { q: string; a: string }[],
  });

  return (
    <div id="top" className={`lp ${jakarta.variable}`}>
      <JsonLd data={jsonLd} />
      <SmoothScroll />
      <InView />
      <LandingHeader />
      <main id="main-content">
        <Hero />
        <Studio />
        <Sync />
        <Features />
        <Engines />
        <Installation />
        <QuickStart />
        <Faq />
        <Close />
      </main>
      <LandingFooter />
    </div>
  );
}
