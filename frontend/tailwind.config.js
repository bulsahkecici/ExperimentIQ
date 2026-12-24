/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      // Values live in src/index.css, one set per theme.
      colors: {
        page: "var(--page)",
        panel: "var(--panel)",
        ink: "var(--ink)",
        muted: "var(--muted)",
        line: "var(--line)",
        control: "var(--control-border)",
        band: "var(--band)",
        action: "var(--action)",
        "on-action": "var(--on-action)",
        good: "var(--good)",
        warn: "var(--warn)",
        bad: "var(--bad)",
      },
      fontFamily: {
        sans: ['"Archivo Variable"', "Arial", "sans-serif"],
      },
    },
  },
  plugins: [],
};
