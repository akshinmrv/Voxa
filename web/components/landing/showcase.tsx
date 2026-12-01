"use client";

import { useRef, useState, useSyncExternalStore, type KeyboardEvent } from "react";

export type Shot = {
  id: string;
  tab: string;
  caption: string;
  alt: string;
  src: string;
  srcSet: string;
  width: number;
  height: number;
};

const noSubscription = () => () => {};

/**
 * The real Studio in four screens behind tabs. Without script the first screen shows and the
 * tabs stay hidden; with it, the arrow keys move between them.
 */
export function Showcase({ shots, label }: { shots: Shot[]; label: string }) {
  const ready = useSyncExternalStore(noSubscription, () => true, () => false);
  const [active, setActive] = useState(0);
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    const last = shots.length - 1;
    const next =
      event.key === "ArrowRight" ? (active === last ? 0 : active + 1)
      : event.key === "ArrowLeft" ? (active === 0 ? last : active - 1)
      : event.key === "Home" ? 0
      : event.key === "End" ? last
      : null;
    if (next === null) return;
    event.preventDefault();
    setActive(next);
    buttons.current[next]?.focus();
  }

  return (
    <>
      <div className="lp-showcase__tabs">
        <div className="lp-tabs" role="tablist" aria-label={label} hidden={!ready}>
          {shots.map((shot, i) => (
            <button
              key={shot.id}
              ref={(el) => {
                buttons.current[i] = el;
              }}
              type="button"
              role="tab"
              id={`shot-tab-${shot.id}`}
              aria-selected={i === active}
              aria-controls="shot-panel"
              tabIndex={i === active ? 0 : -1}
              onClick={() => setActive(i)}
              onKeyDown={onKeyDown}
            >
              {shot.tab}
            </button>
          ))}
        </div>
      </div>
      <figure
        id="shot-panel"
        className="lp-frame"
        role={ready ? "tabpanel" : undefined}
        aria-labelledby={ready ? `shot-tab-${shots[active].id}` : undefined}
      >
        <div className="lp-frame__screen" data-slot="showcase" data-kind="product">
          {shots.map((shot, i) => (
            // eslint-disable-next-line @next/next/no-img-element -- pre-sized WebP captures with their own srcset
            <img
              key={shot.id}
              src={shot.src}
              srcSet={shot.srcSet}
              sizes="(min-width: 78rem) 1220px, 96vw"
              width={shot.width}
              height={shot.height}
              alt={i === active ? shot.alt : ""}
              aria-hidden={i === active ? undefined : true}
              data-active={i === active ? "true" : "false"}
              loading={i === 0 ? "eager" : "lazy"}
              fetchPriority={i === 0 ? "high" : undefined}
              decoding="async"
            />
          ))}
        </div>
      </figure>
      <p className="lp-showcase__caption" aria-live="polite">
        {shots[active].caption}
      </p>
    </>
  );
}
