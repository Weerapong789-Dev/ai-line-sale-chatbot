import { describe, expect, it } from "vitest";
import {
  parsePrepTips,
  parseProducts,
  parsePromotions,
  serializePrepTips,
  serializeProducts,
} from "../serializers";

describe("prompt serializers", () => {
  it("round-trips the products catalog (keyed object ⇄ array)", () => {
    const stored = {
      botox: {
        name: "Botox",
        description: "d",
        price: "1",
        suitable_for: "s",
        downtime: "-",
        tips: "t",
      },
    };
    const products = parseProducts(JSON.stringify(stored));
    expect(products).toEqual([{ key: "botox", ...stored.botox }]);
    expect(serializeProducts(products)).toEqual(stored);
  });

  it("round-trips prep tips (key → [title, body] tuples)", () => {
    const stored = { botox: ["Botox", "• avoid alcohol"] as [string, string] };
    const tips = parsePrepTips(JSON.stringify(stored));
    expect(tips).toEqual([{ key: "botox", title: "Botox", body: "• avoid alcohol" }]);
    expect(serializePrepTips(tips)).toEqual(stored);
  });

  it("returns empty collections for invalid or empty content", () => {
    expect(parseProducts("")).toEqual([]);
    expect(parsePrepTips("not json")).toEqual([]);
    expect(parsePromotions('{"not": "an array"}')).toEqual([]);
  });
});
