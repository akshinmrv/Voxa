"use client";

import { useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";

/** A shell command in a code well, with a button that copies it. */
export function CopyCommand({
  command,
  label,
  copyText,
  copiedText,
  copyLabel,
}: {
  command: string;
  label?: string;
  copyText: string;
  copiedText: string;
  copyLabel: string;
}) {
  const [copied, setCopied] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);

  async function copy() {
    try {
      await navigator.clipboard.writeText(command);
      setCopied(true);
      if (timer.current) clearTimeout(timer.current);
      timer.current = setTimeout(() => setCopied(false), 1600);
    } catch {
      /* No clipboard (an insecure origin, a denied permission): the command stays selectable. */
    }
  }

  return (
    <div className="lp-cmd">
      {label ? <span className="lp-cmd__label">{label}</span> : null}
      <div className="lp-cmd__row">
        {/* A long command scrolls sideways on a phone; tabIndex lets the keyboard scroll it. */}
        <pre tabIndex={0}>
          <code>{command}</code>
        </pre>
        <button
          type="button"
          className="lp-cmd__copy"
          onClick={copy}
          aria-label={copied ? copiedText : copyLabel}
          data-copied={copied ? "true" : undefined}
        >
          {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
          <span>{copied ? copiedText : copyText}</span>
        </button>
      </div>
      <span className="visually-hidden" role="status" aria-live="polite">
        {copied ? copiedText : ""}
      </span>
    </div>
  );
}
