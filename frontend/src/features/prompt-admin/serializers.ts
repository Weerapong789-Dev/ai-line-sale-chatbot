// Pure converters between the DynamoDB prompt-item format (JSON strings, as
// written by backend/scripts/setup_dynamodb.py) and the admin editor's types.
import type { PrepTip, Product, Promotion } from "./types";

/** Prompt titles stored in DynamoDB — must match the backend's prompt_store titles. */
export const PROMPT_TITLES = {
  baseSystem: "Base System Prompt",
  clinicInfo: "Clinic Info",
  products: "Products Catalog",
  promotions: "Promotions",
  prepTips: "Preparation Tips",
} as const;

export type PromptKey = keyof typeof PROMPT_TITLES;

export function parseProducts(content: string): Product[] {
  try {
    const dict = JSON.parse(content) as Record<string, Omit<Product, "key">>;
    return Object.entries(dict).map(([key, v]) => ({ key, ...v }));
  } catch {
    return [];
  }
}

export function serializeProducts(products: Product[]): Record<string, Omit<Product, "key">> {
  return Object.fromEntries(products.map(({ key, ...rest }) => [key, rest]));
}

export function parsePromotions(content: string): Promotion[] {
  try {
    const parsed = JSON.parse(content) as unknown;
    return Array.isArray(parsed) ? (parsed as Promotion[]) : [];
  } catch {
    return [];
  }
}

export function parsePrepTips(content: string): PrepTip[] {
  try {
    const dict = JSON.parse(content) as Record<string, [string, string]>;
    return Object.entries(dict).map(([key, [title, body]]) => ({ key, title, body }));
  } catch {
    return [];
  }
}

export function serializePrepTips(tips: PrepTip[]): Record<string, [string, string]> {
  return Object.fromEntries(tips.map(({ key, title, body }) => [key, [title, body]]));
}
