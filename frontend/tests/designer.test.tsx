import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Designer } from "../src/pages/Designer";

const createExperiment = vi.fn();
const sampleSize = vi.fn();

vi.mock("../src/services/api", () => ({
  api: {
    sampleSize: (...args: unknown[]) => sampleSize(...args),
    createExperiment: (...args: unknown[]) => createExperiment(...args),
    preregister: async () => ({}),
  },
}));
vi.mock("../src/components/Plot", () => ({ default: () => null }));

describe("Designer", () => {
  beforeEach(() => {
    createExperiment.mockReset().mockResolvedValue({ id: 1 });
    sampleSize.mockReset().mockResolvedValue({
      n_total: 4000, n_control: 2000, n_treatment: 2000, alpha_per_comparison: 0.05, power_curve: [],
    });
    render(
      <MemoryRouter>
        <Designer />
      </MemoryRouter>,
    );
  });

  const submit = async () => {
    fireEvent.click(screen.getByRole("button", { name: /pre-register/ }));
    await waitFor(() => expect(createExperiment).toHaveBeenCalled());
    return createExperiment.mock.calls[0][0].config;
  };

  it("freezes the times of the interim looks with the plan", async () => {
    fireEvent.change(screen.getByLabelText(/^Stopping rule/), { target: { value: "obrien_fleming" } });
    fireEvent.change(screen.getByLabelText(/^Planned looks/), { target: { value: "4" } });
    expect((await submit()).information_fractions).toEqual([0.25, 0.5, 0.75, 1]);
  });

  it("sends no look times for a fixed horizon", async () => {
    expect(screen.queryByLabelText(/^Planned looks/)).toBeNull();
    expect(await submit()).not.toHaveProperty("information_fractions");
  });

  const type = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

  it("accepts any valid number, not only multiples of a step", async () => {
    type(/^Significance level/, "0.001");
    type(/^Power/, "0.99");
    type(/^Treatment share/, "0.33");
    type(/^Daily eligible/, "1234");
    type(/^Baseline conversion/, "0.0125");
    // jsdom does not check the step, but a browser refuses to submit other values.
    for (const input of screen.getAllByRole("spinbutton").filter((element) => (element as HTMLInputElement).required))
      expect((input as HTMLInputElement).step).toBe("any");
    await submit();
    expect(sampleSize.mock.calls[0][0]).toMatchObject({
      alpha: 0.001, power: 0.99, allocation: 0.33, daily_traffic: 1234, baseline_rate: 0.0125,
    });
  });

  it.each([
    [/^Name/, "   "],
    [/^Baseline conversion/, ""],
    [/^Minimum practical effect/, "-0.01"],
  ])("does not submit %s with the value '%s'", (label, value) => {
    type(label, value);
    expect((screen.getByLabelText(label) as HTMLInputElement).checkValidity()).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: /pre-register/ }));
    expect(sampleSize).not.toHaveBeenCalled();
  });

  it("keeps showing the registered plan when the form is edited", async () => {
    await submit();
    await screen.findByText("Experiment #1 is pre-registered");
    type(/^Treatment arm labels/, "a, b, c");
    expect(screen.getByText("The analysis plan is now frozen.")).toBeTruthy();
    expect(screen.queryByText("Each treatment arm")).toBeNull();
  });

  it("registers one experiment for a double click", async () => {
    const button = screen.getByRole("button", { name: /pre-register/ });
    fireEvent.click(button);
    fireEvent.click(button);
    await screen.findByText("Experiment #1 is pre-registered");
    expect(createExperiment).toHaveBeenCalledTimes(1);
    expect((button as HTMLButtonElement).disabled).toBe(false);
  });

  it("removes the earlier plan when the next registration fails", async () => {
    await submit();
    await screen.findByText("Experiment #1 is pre-registered");
    createExperiment.mockRejectedValue(new Error("refused"));
    fireEvent.click(screen.getByRole("button", { name: /pre-register/ }));
    await screen.findByRole("alert");
    expect(screen.queryByText("Experiment #1 is pre-registered")).toBeNull();
  });
});
