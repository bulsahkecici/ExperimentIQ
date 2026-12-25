import { useEffect, useRef } from "react";
import { Link, Outlet, useLocation } from "react-router-dom";
import { useTheme } from "../hooks/useTheme";
import { scrollToCurrent, SECTIONS, sectionOf } from "./navigation";

export function Layout() {
  const { dark, toggle } = useTheme();
  const current = sectionOf(useLocation().pathname);
  const nav = useRef<HTMLElement>(null);
  useEffect(() => scrollToCurrent(nav.current), [current]);
  return (
    <div className="min-h-screen pb-16">
      <header className="bg-band text-white">
        <div className="wrap">
          <div className="flex flex-wrap items-center gap-x-8 border-b border-white/25">
            <Link to="/" className="py-3 text-lg font-bold" style={{ fontStretch: "112%" }}>
              ExperimentIQ
            </Link>
            <button className="ml-auto py-3 text-sm hover:underline sm:order-last" onClick={toggle}>
              {dark ? "Light mode" : "Dark mode"}
            </button>
            <nav ref={nav} className="-mx-3 flex w-full overflow-x-auto sm:mx-0 sm:w-auto" aria-label="Main">
              {SECTIONS.map((section) => (
                <Link
                  key={section.label}
                  to={section.pages[0].to}
                  aria-current={section === current ? "true" : undefined}
                  className={`whitespace-nowrap border-b-[3px] px-3 pb-2.5 pt-3 text-[15px] ${
                    section === current ? "border-white font-semibold" : "border-transparent hover:border-white/50"
                  }`}
                >
                  {section.label}
                </Link>
              ))}
            </nav>
          </div>
        </div>
      </header>
      <main>
        <Outlet />
      </main>
    </div>
  );
}
