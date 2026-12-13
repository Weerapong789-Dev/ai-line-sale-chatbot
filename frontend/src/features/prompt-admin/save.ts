// Pure save logic for the Prompt Admin page (no AWS SDK import, so it is unit-testable).
import type { SaveInput } from "./schema";
import { type PromptKey, serializePrepTips, serializeProducts } from "./serializers";

export type SectionFailure = { section: PromptKey; reason: "not_found" | "error" };

export type SaveResult = {
  /** true only when every section was written */
  ok: boolean;
  saved: PromptKey[];
  /** sections whose prompt item does not exist in DynamoDB (no prompt_id) */
  skipped: PromptKey[];
  failed: SectionFailure[];
};

export type SectionUpdate = { key: PromptKey; promptId: string; content: string };

/** Serialise each editor section into the string stored in DynamoDB. */
function buildSectionContents(
  config: SaveInput["config"],
): Array<{ key: PromptKey; content: string }> {
  return [
    { key: "baseSystem", content: config.baseSystem },
    { key: "clinicInfo", content: config.clinicInfo },
    { key: "products", content: JSON.stringify(serializeProducts(config.products), null, 2) },
    { key: "promotions", content: JSON.stringify(config.promotions, null, 2) },
    { key: "prepTips", content: JSON.stringify(serializePrepTips(config.prepTips), null, 2) },
  ];
}

/**
 * DynamoDB UpdateItem input for one prompt item. `attribute_exists(prompt_id)`
 * makes the update fail instead of silently creating a new item when the id
 * is unknown (UpdateItem upserts by default).
 */
export function buildUpdateInput(params: {
  table: string;
  agentId: string;
  promptId: string;
  content: string;
  now: string;
}) {
  return {
    TableName: params.table,
    Key: { agent_id: params.agentId, prompt_id: params.promptId },
    UpdateExpression: "SET #content = :c, updated_at = :u",
    ConditionExpression: "attribute_exists(prompt_id)",
    ExpressionAttributeNames: { "#content": "content" },
    ExpressionAttributeValues: { ":c": params.content, ":u": params.now },
  };
}

/**
 * Write every section that has a prompt id. Sections are written independently
 * (`allSettled`), and the result reports exactly which ones were saved, skipped
 * or failed — the UI must never show a partial save as success.
 */
export async function savePromptSections(
  input: SaveInput,
  update: (u: SectionUpdate) => Promise<unknown>,
): Promise<SaveResult> {
  const sections = buildSectionContents(input.config);
  const skipped = sections.filter(({ key }) => !input.promptIds[key]).map(({ key }) => key);
  const toWrite = sections.filter(({ key }) => input.promptIds[key]);

  const results = await Promise.allSettled(
    toWrite.map(({ key, content }) => update({ key, promptId: input.promptIds[key], content })),
  );

  const saved: PromptKey[] = [];
  const failed: SectionFailure[] = [];
  results.forEach((result, i) => {
    const section = toWrite[i].key;
    if (result.status === "fulfilled") {
      saved.push(section);
    } else {
      const name = (result.reason as { name?: string } | undefined)?.name;
      failed.push({
        section,
        reason: name === "ConditionalCheckFailedException" ? "not_found" : "error",
      });
    }
  });

  return { ok: skipped.length === 0 && failed.length === 0, saved, skipped, failed };
}
