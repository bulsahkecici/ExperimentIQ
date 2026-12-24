import { useSyncExternalStore } from "react";

const KEY = "eiq-theme";
const listeners = new Set<() => void>();
let dark = localStorage.getItem(KEY) === "dark";
document.documentElement.classList.toggle("dark", dark);

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function toggle() {
  dark = !dark;
  document.documentElement.classList.toggle("dark", dark);
  localStorage.setItem(KEY, dark ? "dark" : "light");
  listeners.forEach((listener) => listener());
}

/** Shared by the header button and the charts, which need concrete colours. */
export function useTheme() {
  return { dark: useSyncExternalStore(subscribe, () => dark), toggle };
}
