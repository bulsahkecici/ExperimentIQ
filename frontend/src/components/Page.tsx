import { useEffect, useRef, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { ErrorBanner } from "./ErrorBanner";
import { scrollToCurrent, sectionOf } from "./navigation";

type PageProps = { title: string; lead?: ReactNode; error?: string | null; action?: ReactNode; children?: ReactNode };

/** Page header (title, action, tabs of the current section) and the page body. */
export function Page({ title, lead, error = null, action, children }: PageProps) {
  const { pathname, search } = useLocation();
  const tabs = sectionOf(pathname)?.pages ?? [];
  const tabBar = useRef<HTMLElement>(null);
  useEffect(() => scrollToCurrent(tabBar.current), []);
  useEffect(() => {
    document.title = `${title} | ExperimentIQ`;
  }, [title]);
  return (
    <>
      <div className="bg-band text-white">
        <div className="wrap pt-8">
          <div className="flex flex-wrap items-end justify-between gap-4 pb-7">
            <div className="min-w-0">
              <h1>{title}</h1>
              {lead && <p className="mt-2 max-w-[68ch] text-white/90">{lead}</p>}
            </div>
            {action}
          </div>
          {tabs.length > 1 && (
            <nav ref={tabBar} className="-mx-3 flex overflow-x-auto" aria-label="Section">
              {tabs.map((tab) => (
                <NavLink
                  key={tab.to}
                  // The query names the experiment on the result pages; the tabs keep it.
                  to={{ pathname: tab.to, search }}
                  className={({ isActive }) =>
                    `whitespace-nowrap rounded-t-[3px] px-3 py-2 text-sm ${isActive ? "bg-page font-semibold text-ink" : "hover:underline"}`
                  }
                >
                  {tab.label}
                </NavLink>
              ))}
            </nav>
          )}
        </div>
      </div>
      <div className="wrap pt-8">
        <ErrorBanner message={error} />
        {children}
      </div>
    </>
  );
}

export function Section({ title, note, children }: { title?: string; note?: ReactNode; children: ReactNode }) {
  return (
    <section className="mb-10">
      {title && <h2>{title}</h2>}
      {note && <p className="mt-1 max-w-[75ch] text-sm text-muted">{note}</p>}
      <div className={title || note ? "mt-3" : ""}>{children}</div>
    </section>
  );
}

/** Label/value pairs separated by rules. */
export function Figures({ items }: { items: Array<[label: string, value: ReactNode]> }) {
  return (
    <dl className={`grid grid-cols-2 gap-x-6 sm:gap-x-8 ${items.length % 4 === 0 ? "lg:grid-cols-4" : "sm:grid-cols-3"}`}>
      {items.map(([label, value]) => (
        <div key={label} className="border-t border-line py-3">
          <dt className="text-sm text-muted">{label}</dt>
          <dd className="mt-0.5 break-words text-lg font-semibold sm:text-xl">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function DataTable({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="data-table">
        <thead>
          <tr>
            {head.map((label) => (
              <th key={label}>{label}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function Field({ label, help, children }: { label: ReactNode; help?: string; children: ReactNode }) {
  return (
    <label className="block text-sm font-semibold">
      {label}
      <span className="mt-1 block font-normal">{children}</span>
      {help && <span className="mt-1 block font-normal text-muted">{help}</span>}
    </label>
  );
}

export function Empty({ text }: { text: ReactNode }) {
  return <p className="border-y border-line py-6 text-muted">{text}</p>;
}
