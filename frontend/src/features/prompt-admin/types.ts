export type Product = {
  key: string;
  name: string;
  description: string;
  price: string;
  suitable_for: string;
  downtime: string;
  tips: string;
};

export type Promotion = {
  title: string;
  category: string;
  detail: string;
  original: string;
  sale: string;
  saving: string;
  valid: string;
};

export type PrepTip = {
  key: string;
  title: string;
  body: string;
};

export type PromptConfig = {
  baseSystem: string;
  clinicInfo: string;
  products: Product[];
  promotions: Promotion[];
  prepTips: PrepTip[];
};

/** Initial editor state before prompts are loaded from DynamoDB. */
export const EMPTY_CONFIG: PromptConfig = {
  baseSystem: "",
  clinicInfo: "",
  products: [],
  promotions: [],
  prepTips: [],
};
