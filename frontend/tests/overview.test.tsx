import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { Overview } from "../src/pages/Overview";

vi.mock("../src/services/api", () => ({
  api: {
    experiments: async () => [],
    results: async () => {
      throw new Error("not found");
    },
    seedDemo: async () => ({ experiment_id: 1 }),
    analyze: async () => ({}),
  },
}));

vi.mock("../src/components/Plot", () => ({
  default: () => null,
}));

describe("Overview", () => {
  it("renders the overview heading", async () => {
    render(
      <MemoryRouter>
        <Overview />
      </MemoryRouter>,
    );
    expect(await screen.findByText("Experiment status")).toBeTruthy();
  });
});
