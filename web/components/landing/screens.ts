/**
 * Captures of the real Voxa Studio in each language, served from web/public/screens as WebP
 * (made from docs/assets/app-<locale>.png and Playwright captures of the console). The console
 * build leaves the folder out (scripts/build-console.mjs).
 */
const SCREENS = {
  dub: { widths: [960, 1640], width: 1640, height: 1025 },
  studio: { widths: [960, 1600, 2400], width: 2400, height: 1500 },
  voices: { widths: [960, 1600], width: 1600, height: 1000 },
  engines: { widths: [960, 1600], width: 1600, height: 1000 },
} as const;

export type ScreenName = keyof typeof SCREENS;

const LOCALES = new Set(["en", "az", "tr"]);

export function screen(name: ScreenName, locale: string) {
  const loc = LOCALES.has(locale) ? locale : "en";
  const { widths, width, height } = SCREENS[name];
  const url = (w: number) => `/screens/${name}-${loc}-${w}.webp`;
  return {
    src: url(widths[widths.length - 1]),
    srcSet: widths.map((w) => `${url(w)} ${w}w`).join(", "),
    width,
    height,
  };
}
