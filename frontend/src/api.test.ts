import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, filterAlerts, formatTime, groups, valueText } from "./api";
import type { Alert, Fact } from "./api";

afterEach(() => vi.unstubAllGlobals());

describe("console data and API contract", () => {
  it("provides eleven demo identities across nine role categories", () => {
    const roles = groups.flatMap((group) => [...group.identities]);
    expect(new Set(roles.map(([id]) => id)).size).toBe(11);
    expect(groups.map((group) => group.identities.length)).toEqual([2, 2, 1, 1, 1, 1, 1, 1, 1]);
  });

  it("uses a same-origin GET for session restore", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ id: "qa" })));
    vi.stubGlobal("fetch", fetch);
    expect(await api("/me")).toEqual({ id: "qa" });
    expect(fetch.mock.calls[0][0]).toBe("/api/me");
    expect(fetch.mock.calls[0][1]).toMatchObject({ method: "GET", credentials: "same-origin", body: undefined });
  });

  it("carries CSRF on a review mutation and surfaces denial", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "Invalid request token." }), { status: 403 }));
    vi.stubGlobal("fetch", fetch);
    const body = { pack: "pack-a", confirmed: true };
    await expect(api("/alerts/ALT-001/review", { csrf: "abc", body })).rejects.toEqual(new ApiError(403, "Invalid request token."));
    const request = fetch.mock.calls[0][1];
    expect(request.method).toBe("POST");
    expect(request.headers.get("X-CSRF-Token")).toBe("abc");
    expect(request.body).toBe(JSON.stringify(body));
  });

  it("filters alert, customer and rule fields together with the review state", () => {
    const list: Alert[] = [
      { id: "ALT-001", customer: "SYN-C-001", name: "Aarav Kulkarni", trigger: "Cash deposit", age: 28, status: "assigned", gaps: 0, pack_status: "deterministic" },
      { id: "ALT-002", customer: "SYN-C-002", name: "Maya Deshmukh", trigger: "Cash transfer", age: 29, status: "close", gaps: 1, pack_status: "accepted" },
    ];
    expect(filterAlerts(list, " CASH ", "close")).toEqual([list[1]]);
    expect(filterAlerts(list, "syn-c-001", "")).toEqual([list[0]]);
    expect(filterAlerts(list, "deshmukh", "")).toEqual([list[1]]);
    expect(filterAlerts(list, "alt-002", "assigned")).toEqual([]);
  });

  it("keeps unknowns distinct and formats exact decimal money and source times", () => {
    const fact: Fact = { id: "F01", kind: "net", label: "Net inflow", source_ids: ["SRC-T01"], value: "-1234567.08" };
    expect(valueText(fact)).toBe("−₹12,34,567.08");
    expect(valueText({ ...fact, value: null })).toBe("Unknown");
    expect(formatTime("2026-11-25T12:00:00+00:00")).toBe("25 Nov 2026, 17:30 IST");
    expect(formatTime(null)).toBe("Unknown");
  });
});
