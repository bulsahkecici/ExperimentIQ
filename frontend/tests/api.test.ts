import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/services/api";

afterEach(() => vi.unstubAllGlobals());

const reply = (body: unknown, status = 200) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

describe("api", () => {
  it("polls a simulation job until it completes", async () => {
    const fetchMock = vi
      .fn()
      .mockReturnValueOnce(reply({ job_id: "j1", status: "queued" }, 202))
      .mockReturnValueOnce(reply({ id: "j1", status: "running", result: null, error: null }))
      .mockReturnValueOnce(reply({ id: "j1", status: "completed", result: { mode: "quick" }, error: null }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(api.runSimulation("quick", 0)).resolves.toEqual({ mode: "quick" });
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("surfaces FastAPI validation messages", async () => {
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(reply({ detail: [{ msg: "Input should be 'quick'" }] }, 422)));
    await expect(api.runSimulation("full", 0)).rejects.toThrow("Input should be 'quick'");
  });
});
