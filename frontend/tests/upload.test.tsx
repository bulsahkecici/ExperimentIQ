import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Upload } from "../src/pages/Upload";

const upload = vi.fn();
const map = vi.fn();

vi.mock("../src/services/api", () => ({
  api: {
    experiments: async () => [{ id: 1, name: "a", status: "DRAFT" }, { id: 2, name: "b", status: "DRAFT" }],
    upload: (...args: unknown[]) => upload(...args),
    map: (...args: unknown[]) => map(...args),
  },
}));

const send = () => fireEvent.click(screen.getByRole("button", { name: "Upload CSV or Parquet" }));

describe("Upload", () => {
  beforeEach(async () => {
    upload.mockReset().mockResolvedValue({ n_rows: 5, columns: ["user_id", "variant"], suggested_mapping: {} });
    map.mockReset();
    render(<MemoryRouter><Upload /></MemoryRouter>);
    await screen.findByText("#1 a");
  });

  const choose = (id: string) => fireEvent.change(screen.getByLabelText("Experiment"), { target: { value: id } });
  const pick = () => fireEvent.change(screen.getByLabelText("File"), { target: { files: [new File(["x"], "d.csv")] } });

  it("says what is missing instead of doing nothing", async () => {
    send();
    expect((await screen.findByRole("alert")).textContent).toBe("Select an experiment.");
    choose("1");
    send();
    expect((await screen.findByRole("alert")).textContent).toBe("Choose a CSV or Parquet file.");
    expect(upload).not.toHaveBeenCalled();
  });

  it("does not show an old success next to a new error", async () => {
    choose("1");
    pick();
    send();
    await screen.findByText("Uploaded 5 rows.");
    upload.mockRejectedValue(new Error("Could not parse d.csv"));
    send();
    await screen.findByRole("alert");
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryByText("Column mapping")).toBeNull();
  });

  it("does not offer the mapping of one experiment for another", async () => {
    choose("1");
    pick();
    send();
    await screen.findByText("Column mapping");
    choose("2");
    expect(screen.queryByText("Column mapping")).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("reports a refused mapping as an error only", async () => {
    map.mockRejectedValue(new Error("Missing required columns after mapping: ['variant']"));
    choose("1");
    pick();
    send();
    fireEvent.click(await screen.findByRole("button", { name: "Save mapping" }));
    expect((await screen.findByRole("alert")).textContent).toContain("variant");
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.getByText("Column mapping")).toBeTruthy();
  });
});
