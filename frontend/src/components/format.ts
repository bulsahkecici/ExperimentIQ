export function fmtNum(value: unknown, digits = 3): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  // toFixed alone turns 0.0445 into 0.044, because the stored binary value is slightly smaller.
  const scale = 10 ** digits;
  return (Math.round(value * scale) / scale).toFixed(digits);
}

export function fmtPct(value: unknown, digits = 2): string {
  return typeof value === "number" && Number.isFinite(value) ? `${(value * 100).toFixed(digits)}%` : "—";
}

export function fmtMoney(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value)
    ? value.toLocaleString(undefined, { maximumFractionDigits: 0 })
    : "—";
}

/** A confidence level: 0.95 is "95%", 0.975 is "97.5%". */
export function fmtLevel(level: number): string {
  return `${Math.round(level * 1000) / 10}%`;
}

/** p-values below the display precision are shown as a bound, never as zero. */
export function fmtP(value: unknown, digits = 4): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  const floor = 10 ** -digits;
  return value < floor ? `< ${floor.toFixed(digits)}` : value.toFixed(digits);
}

const signed = (text: string, value: number) => (value > 0 ? `+${text}` : text);

/** A difference in the primary metric: percentage points for rates, metric units otherwise. */
export function fmtLift(value: unknown, isRate: boolean, digits = isRate ? 2 : 4): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  return isRate ? `${signed((value * 100).toFixed(digits), value)} pp` : signed(value.toFixed(digits), value);
}

export function fmtLiftRange(low: unknown, high: unknown, isRate: boolean, digits?: number): string {
  if (typeof low !== "number" || typeof high !== "number") return "—";
  return `${fmtLift(low, isRate, digits).replace(" pp", "")} to ${fmtLift(high, isRate, digits)}`;
}

export function fmtCount(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value) ? value.toLocaleString("en-US") : "—";
}
