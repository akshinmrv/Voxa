"use client";

import { useEffect } from "react";
import Lenis from "lenis";
import "lenis/dist/lenis.css";

/**
 * Smooth wheel scrolling for the landing page only. Lenis eases the page toward where the wheel
 * points on every animation frame, so it moves at whatever rate the display refreshes (60, 90,
 * 120 or 144 Hz) and stays frame-rate independent. Touch keeps the device's own scrolling, and
 * under prefers-reduced-motion Lenis follows the wheel 1:1 and jumps to anchors at once.
 */
export function SmoothScroll() {
  useEffect(() => {
    const lenis = new Lenis({
      autoRaf: true,
      lerp: 0.1,
      smoothWheel: true,
      // In-page links (#install, #faq) glide too. Lenis honours html's scroll-padding-top
      // (landing.css), which keeps a section's head clear of the floating nav.
      anchors: true,
      stopInertiaOnNavigate: true,
    });
    return () => lenis.destroy();
  }, []);

  return null;
}
