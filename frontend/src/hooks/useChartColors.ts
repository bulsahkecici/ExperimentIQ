import { useTheme } from "./useTheme";

// Control is the grey baseline and treatment the coloured series on every chart.
const LIGHT = {
  control: "#80868f",
  controlFill: "rgba(128,134,143,0.12)",
  treatment: "#2447d8",
  treatmentFill: "rgba(36,71,216,0.10)",
  ink: "#15171c",
  muted: "#5b606b",
  grid: "#e4e6ea",
  surface: "#ffffff",
};

const DARK: typeof LIGHT = {
  control: "#9097a3",
  controlFill: "rgba(144,151,163,0.14)",
  treatment: "#7c95ff",
  treatmentFill: "rgba(124,149,255,0.14)",
  ink: "#eceef2",
  muted: "#a3a9b6",
  grid: "#2c303a",
  surface: "#15171c",
};

export function useChartColors() {
  return useTheme().dark ? DARK : LIGHT;
}
