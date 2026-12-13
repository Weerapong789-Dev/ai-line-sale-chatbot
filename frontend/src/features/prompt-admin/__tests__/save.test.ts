import { describe, expect, it, vi } from "vitest";
import { LIMITS, saveInputSchema, type SaveInput } from "../schema";
import { buildUpdateInput, savePromptSections, type SectionUpdate } from "../save";

const validInput = (): SaveInput => ({
  config: {
    baseSystem: "You are Mali.",
    clinicInfo: "Demo Aesthetic Clinic",
    products: [
      {
        key: "botox",
        name: "Botox",
        description: "",
        price: "2,900",
        suitable_for: "",
        downtime: "",
        tips: "",
      },
    ],
    promotions: [
      {
        title: "Glow",
        category: "whitening",
        detail: "",
        original: "",
        sale: "",
        saving: "",
        valid: "",
      },
    ],
    prepTips: [{ key: "botox", title: "Botox", body: "• no alcohol" }],
  },
  promptIds: {
    baseSystem: "PROMPT-AAAAAAAAAAAA",
    clinicInfo: "PROMPT-BBBBBBBBBBBB",
    products: "PROMPT-CCCCCCCCCCCC",
    promotions: "PROMPT-DDDDDDDDDDDD",
    prepTips: "PROMPT-EEEEEEEEEEEE",
  },
});

describe("saveInputSchema (replaces z.custom)", () => {
  it("accepts a well-formed payload", () => {
    expect(saveInputSchema.safeParse(validInput()).success).toBe(true);
  });

  it.each([
    ["non-object payload", []],
    ["missing config", { promptIds: validInput().promptIds }],
    ["unknown top-level key", { ...validInput(), extra: true }],
    [
      "oversized system prompt",
      {
        ...validInput(),
        config: { ...validInput().config, baseSystem: "x".repeat(LIMITS.baseSystem + 1) },
      },
    ],
    [
      "product with empty key",
      {
        ...validInput(),
        config: {
          ...validInput().config,
          products: [{ ...validInput().config.products[0], key: " " }],
        },
      },
    ],
    [
      "product with unexpected field",
      {
        ...validInput(),
        config: {
          ...validInput().config,
          products: [{ ...validInput().config.products[0], admin: true }],
        },
      },
    ],
    [
      "too many promotions",
      {
        ...validInput(),
        config: {
          ...validInput().config,
          promotions: Array(LIMITS.items + 1).fill(validInput().config.promotions[0]),
        },
      },
    ],
    ["non-string field", { ...validInput(), config: { ...validInput().config, clinicInfo: 42 } }],
    [
      "prompt id with injection characters",
      { ...validInput(), promptIds: { ...validInput().promptIds, products: "x; DROP" } },
    ],
  ])("rejects %s", (_label, payload) => {
    expect(saveInputSchema.safeParse(payload).success).toBe(false);
  });
});

describe("buildUpdateInput", () => {
  it("only updates existing items (no upsert)", () => {
    const input = buildUpdateInput({
      table: "prompts-setup-dev",
      agentId: "demo-agent",
      promptId: "PROMPT-1",
      content: "c",
      now: "2026-01-01 00:00:00",
    });
    expect(input.ConditionExpression).toBe("attribute_exists(prompt_id)");
    expect(input.Key).toEqual({ agent_id: "demo-agent", prompt_id: "PROMPT-1" });
  });
});

describe("savePromptSections", () => {
  it("reports success only when every section is written", async () => {
    const update = vi.fn(async () => ({}));
    const result = await savePromptSections(validInput(), update);
    expect(result).toEqual({
      ok: true,
      saved: ["baseSystem", "clinicInfo", "products", "promotions", "prepTips"],
      skipped: [],
      failed: [],
    });
    expect(update).toHaveBeenCalledTimes(5);
  });

  it("reports sections without a prompt id as skipped (not silently saved)", async () => {
    const input = validInput();
    input.promptIds.promotions = "";
    const update = vi.fn(async () => ({}));
    const result = await savePromptSections(input, update);
    expect(result.ok).toBe(false);
    expect(result.skipped).toEqual(["promotions"]);
    expect(update).toHaveBeenCalledTimes(4);
  });

  it("reports failed sections with a sanitised reason and keeps the others", async () => {
    const update = vi.fn(async ({ key }: SectionUpdate) => {
      if (key === "products") {
        throw Object.assign(new Error("The conditional request failed"), {
          name: "ConditionalCheckFailedException",
        });
      }
      if (key === "prepTips") throw new Error("AccessDenied: arn:aws:iam::123:role/secret");
      return {};
    });
    const result = await savePromptSections(validInput(), update);
    expect(result.ok).toBe(false);
    expect(result.saved).toEqual(["baseSystem", "clinicInfo", "promotions"]);
    expect(result.failed).toEqual([
      { section: "products", reason: "not_found" },
      { section: "prepTips", reason: "error" },
    ]);
    expect(JSON.stringify(result)).not.toContain("arn:aws");
  });

  it("serialises products and prep tips into the stored DynamoDB format", async () => {
    const writes: Record<string, string> = {};
    await savePromptSections(validInput(), async ({ key, content }) => {
      writes[key] = content;
    });
    expect(JSON.parse(writes.products)).toEqual({
      botox: {
        name: "Botox",
        description: "",
        price: "2,900",
        suitable_for: "",
        downtime: "",
        tips: "",
      },
    });
    expect(JSON.parse(writes.prepTips)).toEqual({ botox: ["Botox", "• no alcohol"] });
  });
});
