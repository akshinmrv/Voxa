/**
 * A head set the way the landing sets heads: each sentence on a line of its own, without the
 * full stop (Plus Jakarta Sans draws its period with wide side bearings, so a stop after a heavy,
 * tightly tracked word reads as a stray mark). The message keeps its punctuation for every other
 * use: structured data, screen readers through the aria-label.
 */
export function Lines({ text }: { text: string }) {
  const parts = text
    .split(/(?<=[.!?])\s+/)
    .map((part) => part.replace(/\.$/, ""))
    .filter(Boolean);
  if (parts.length === 1) return <>{parts[0]}</>;
  return (
    <>
      {parts.map((part) => (
        <span key={part} className="lp-line">
          {part}
        </span>
      ))}
    </>
  );
}
