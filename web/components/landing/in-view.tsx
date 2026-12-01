"use client";

import { useEffect } from "react";

/**
 * Marks the page's drawings while they are on screen (data-inview="true"), so their loops run
 * only then and the timing diagram plays as it scrolls in. Without script nothing moves and
 * everything is visible.
 */
export function InView() {
  useEffect(() => {
    const targets = document.querySelectorAll<HTMLElement>("[data-anim], [data-observe]");
    const io = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const el = entry.target as HTMLElement;
          if (entry.isIntersecting) el.dataset.inview = "true";
          else if (el.hasAttribute("data-anim")) el.dataset.inview = "false";
        }
      },
      { rootMargin: "0px 0px -15% 0px" },
    );
    targets.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, []);

  return null;
}
