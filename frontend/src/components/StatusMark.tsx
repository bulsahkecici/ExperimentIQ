import type { Tone } from "./status";

const MARK: Record<Tone, string> = { good: "✓", warn: "!", bad: "✕", neutral: "–" };
const COLOR: Record<Tone, string> = { good: "text-good", warn: "text-warn", bad: "text-bad", neutral: "text-muted" };

/** A state is always a mark plus a word, never colour alone. */
export function StatusMark({ tone, children }: { tone: Tone; children: string }) {
  return (
    <span className="inline-flex items-baseline gap-1.5">
      <span aria-hidden="true" className={`font-bold ${COLOR[tone]}`}>
        {MARK[tone]}
      </span>
      <span>{children}</span>
    </span>
  );
}
