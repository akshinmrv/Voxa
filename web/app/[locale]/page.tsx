import { Mona_Sans } from "next/font/google";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { landingJsonLd } from "@/lib/structured-data";
import { JsonLd } from "@/components/seo/json-ld";
import { LandingHeader } from "@/components/landing/landing-header";
import { Hero } from "@/components/landing/hero";
import { Sync } from "@/components/landing/sync";
import { Studio } from "@/components/landing/studio";
import { Engines } from "@/components/landing/engines";
import { Installation } from "@/components/landing/installation";
import { QuickStart } from "@/components/landing/quick-start";
import { Faq } from "@/components/landing/faq";
import { Close } from "@/components/landing/close";
import { LandingFooter } from "@/components/landing/landing-footer";
import { SmoothScroll } from "@/components/landing/smooth-scroll";
import "@/components/landing/landing.css";

// The landing's one family, at two widths: expanded and light for the heads, normal for reading.
// latin-ext carries Azerbaijani (ə) and Turkish (ş ğ ı). Only this page loads it.
const monaSans = Mona_Sans({
  variable: "--font-mona",
  subsets: ["latin", "latin-ext"],
  axes: ["wdth"],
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
    <div id="top" className={`lp ${monaSans.variable}`}>
      <JsonLd data={jsonLd} />
      <SmoothScroll />
      <LandingHeader />
      <main id="main-content">
        <Hero />
        <Sync />
        <Studio />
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
