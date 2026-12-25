import { Fragment, type ReactNode } from "react";
import { toneOf, type Tone } from "./status";

const FILL = { good: "var(--fill-good)", bad: "var(--fill-bad)", warn: "var(--fill-neutral)", neutral: "var(--fill-neutral)" };

type VerdictProps = { label: string; tone?: Tone; codes?: string[]; figure?: { value: string; caption: string }; children?: ReactNode };

/** The decision label on a solid field; the colour repeats what the label says. */
export function Verdict({ label, tone = toneOf(label), codes = [], figure, children }: VerdictProps) {
  return (
    <section aria-label="Decision" className="mb-10 rounded-[3px] px-5 py-6 text-white sm:px-7" style={{ background: FILL[tone] }}>
      <div className="flex flex-wrap items-start justify-between gap-x-10 gap-y-6">
        <div className="min-w-0 max-w-[72ch] flex-1 basis-80">
          <p className="break-words text-[32px] font-bold leading-none sm:text-[46px]" style={{ fontStretch: "118%" }}>
            {/* Long labels may wrap, but only after an underscore. */}
            {label.split(/(?<=_)/).map((part, i) => (
              <Fragment key={i}>
                {i > 0 && <wbr />}
                {part}
              </Fragment>
            ))}
          </p>
          <div className="mt-4 space-y-2">{children}</div>
          {codes.length > 0 && <p className="mt-4 text-[13px] text-white/90">{codes.join(", ")}</p>}
      </div>
        {figure && (
          <div className="sm:text-right">
            <p className="text-[32px] font-bold leading-none sm:text-[46px]">{figure.value}</p>
            <p className="mt-4 text-white/90">{figure.caption}</p>
          </div>
        )}
      </div>
    </section>
  );
}
