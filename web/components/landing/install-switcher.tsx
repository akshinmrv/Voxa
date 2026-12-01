"use client";

import { useRef, useState, useSyncExternalStore, type KeyboardEvent, type ReactNode } from "react";

type Tab = { id: string; label: string; panel: ReactNode };

const noSubscription = () => () => {};

/**
 * Tabs over the install routes. Rendered on the server with every panel showing, in order, so
 * the page works without script; once it runs, one panel shows and the arrow keys move between
 * the tabs.
 */
export function InstallSwitcher({ tabs, label }: { tabs: Tab[]; label: string }) {
  // False while the server renders (every panel shows), true once the page runs in a browser.
  const ready = useSyncExternalStore(noSubscription, () => true, () => false);
  const [active, setActive] = useState(0);
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    const last = tabs.length - 1;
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
    <div className={ready ? "lp-switch is-ready" : "lp-switch"}>
      <div className="lp-tabs" role="tablist" aria-label={label} hidden={!ready}>
        {tabs.map((tab, i) => (
          <button
            key={tab.id}
            ref={(el) => {
              buttons.current[i] = el;
            }}
            type="button"
            role="tab"
            id={`install-tab-${tab.id}`}
            aria-selected={i === active}
            aria-controls={`install-${tab.id}`}
            tabIndex={i === active ? 0 : -1}
            onClick={() => setActive(i)}
            onKeyDown={onKeyDown}
          >
            {tab.label}
          </button>
        ))}
      </div>
      {tabs.map((tab, i) => (
        <section
          key={tab.id}
          id={`install-${tab.id}`}
          className="lp-route"
          role={ready ? "tabpanel" : undefined}
          aria-labelledby={ready ? `install-tab-${tab.id}` : undefined}
          aria-label={ready ? undefined : tab.label}
          hidden={ready && i !== active}
        >
          {tab.panel}
        </section>
      ))}
    </div>
  );
}
