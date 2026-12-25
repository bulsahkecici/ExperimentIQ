export type NavSection = { label: string; pages: Array<{ to: string; label: string }> };

export const SECTIONS: NavSection[] = [
  { label: "Overview", pages: [{ to: "/", label: "Overview" }] },
  { label: "Design", pages: [{ to: "/designer", label: "Designer" }] },
  {
    label: "Data",
    pages: [
      { to: "/upload", label: "Upload" },
      { to: "/quality", label: "Quality checks" },
    ],
  },
  {
    label: "Results",
    pages: [
      { to: "/decision", label: "Decision" },
      { to: "/frequentist", label: "Frequentist" },
      { to: "/bayesian", label: "Bayesian" },
      { to: "/cuped", label: "Variance reduction" },
      { to: "/sequential", label: "Sequential" },
      { to: "/segments", label: "Segments" },
      { to: "/impact", label: "Business impact" },
    ],
  },
  { label: "History", pages: [{ to: "/history", label: "History" }] },
  {
    label: "Reference",
    pages: [
      { to: "/methodology", label: "Methodology" },
      { to: "/benchmarks", label: "Benchmarks" },
      { to: "/settings", label: "Settings" },
    ],
  },
];

/** On narrow screens the navigation bars scroll; keep the current link in view. */
export function scrollToCurrent(bar: HTMLElement | null) {
  const active = bar?.querySelector<HTMLElement>("[aria-current]");
  if (bar && active) bar.scrollLeft = active.offsetLeft - bar.offsetLeft - 48;
}

export function sectionOf(pathname: string): NavSection | undefined {
  return SECTIONS.find((section) => section.pages.some((page) => page.to === pathname));
}
