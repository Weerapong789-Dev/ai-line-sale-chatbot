import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchConversations, fetchTotals, normaliseStatus, normaliseSubStatus } from "../api";

describe("status normalisation", () => {
  it("maps backend STATUS values to dashboard labels", () => {
    expect(normaliseStatus("Closed Win")).toBe("Closed (Success)");
    expect(normaliseStatus("Booking")).toBe("Booking Intent");
    expect(normaliseStatus("Qualified")).toBe("Qualified");
  });

  it("maps SUB_STATUS values and defaults to Greeting", () => {
    expect(normaliseSubStatus("Appointment")).toBe("Appointment Confirmed");
    expect(normaliseSubStatus("")).toBe("Greeting");
  });
});

describe("dashboard API client", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("normalises raw /dashboard-data records", async () => {
    const payload = {
      conversations: [
        {
          conversation_id: "C1",
          lead_source: "tiktok",
          status: "Closed Win",
          status_level_1: "Inquired",
          status_level_2: "Closed Win",
          sentiment_score: 3,
          revenue_value: 4900,
          is_converted: "success",
          bot_enabled: false,
        },
      ],
      messages: [],
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify(payload), { status: 200 })),
    );

    const [conv] = await fetchConversations();
    expect(conv.lead_source).toBe("facebook"); // unknown channels fall back
    expect(conv.status_journey).toEqual(["Inquired", "Closed (Success)"]);
    expect(conv.sentiment_score).toBe(1); // clamped to [0, 1]
    expect(conv.bot_enabled).toBe(false);

    const totals = await fetchTotals();
    expect(totals).toMatchObject({ conversations: 1, successCount: 1, revenue: 4900 });
  });
});
