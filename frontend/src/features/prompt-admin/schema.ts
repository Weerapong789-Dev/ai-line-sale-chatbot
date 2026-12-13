// Runtime validation for the Prompt Admin save request. Server functions receive
// untrusted JSON from the browser, so the payload is checked here instead of
// being trusted via a type-only `z.custom<...>()`.
import { z } from "zod";

export const LIMITS = {
  baseSystem: 20_000,
  clinicInfo: 5_000,
  field: 2_000,
  key: 100,
  items: 100,
} as const;

const text = (max: number = LIMITS.field) => z.string().max(max);
const itemKey = z.string().trim().min(1, "key is required").max(LIMITS.key);

const productSchema = z
  .object({
    key: itemKey,
    name: text(),
    description: text(),
    price: text(),
    suitable_for: text(),
    downtime: text(),
    tips: text(),
  })
  .strict();

const promotionSchema = z
  .object({
    title: text(),
    category: text(),
    detail: text(),
    original: text(),
    sale: text(),
    saving: text(),
    valid: text(),
  })
  .strict();

const prepTipSchema = z.object({ key: itemKey, title: text(), body: text() }).strict();

const promptConfigSchema = z
  .object({
    baseSystem: text(LIMITS.baseSystem),
    clinicInfo: text(LIMITS.clinicInfo),
    products: z.array(productSchema).max(LIMITS.items),
    promotions: z.array(promotionSchema).max(LIMITS.items),
    prepTips: z.array(prepTipSchema).max(LIMITS.items),
  })
  .strict();

// "" means the item does not exist in DynamoDB yet (the section is then reported as skipped).
const promptId = z
  .string()
  .max(128)
  .regex(/^[A-Za-z0-9_-]*$/, "invalid prompt id");

const promptIdsSchema = z
  .object({
    baseSystem: promptId,
    clinicInfo: promptId,
    products: promptId,
    promotions: promptId,
    prepTips: promptId,
  })
  .strict();

export const saveInputSchema = z
  .object({ config: promptConfigSchema, promptIds: promptIdsSchema })
  .strict();

export type SaveInput = z.infer<typeof saveInputSchema>;
