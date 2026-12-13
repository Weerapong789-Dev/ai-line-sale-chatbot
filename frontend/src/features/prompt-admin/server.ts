// Server functions (run on the TanStack Start server, never in the browser)
// that read and write the bot's prompt items in DynamoDB.
//
// Credentials come from the AWS SDK default provider chain: an IAM role on
// App Runner / ECS, or AWS_PROFILE / AWS_ACCESS_KEY_ID in local development.
import { createServerFn } from "@tanstack/react-start";
import { DynamoDBClient } from "@aws-sdk/client-dynamodb";
import { DynamoDBDocumentClient, QueryCommand, UpdateCommand } from "@aws-sdk/lib-dynamodb";
import type { PromptConfig } from "./types";
import { saveInputSchema } from "./schema";
import { type SaveResult, buildUpdateInput, savePromptSections } from "./save";
import {
  PROMPT_TITLES,
  type PromptKey,
  parsePrepTips,
  parseProducts,
  parsePromotions,
} from "./serializers";

const TABLE = () => process.env.DYNAMODB_PROMPT_TABLE ?? "prompts-setup-dev";
const AGENT_ID = () => process.env.DYNAMODB_AGENT_ID ?? "demo-agent";
const INDEX = () => process.env.DYNAMODB_PROMPT_INDEX ?? "AgentIdIndex";

function makeClient() {
  const raw = new DynamoDBClient({ region: process.env.AWS_REGION ?? "ap-southeast-1" });
  return DynamoDBDocumentClient.from(raw, {
    marshallOptions: { removeUndefinedValues: true },
  });
}

export type LoadedPrompts = {
  config: PromptConfig;
  promptIds: Record<PromptKey, string>;
};

export const loadPromptsFromDynamo = createServerFn({ method: "GET" }).handler(
  async (): Promise<LoadedPrompts> => {
    const client = makeClient();

    const resp = await client.send(
      new QueryCommand({
        TableName: TABLE(),
        IndexName: INDEX(),
        KeyConditionExpression: "agent_id = :aid AND is_active = :active",
        ExpressionAttributeValues: { ":aid": AGENT_ID(), ":active": "true" },
      }),
    );

    const byTitle: Record<string, { prompt_id: string; content: string }> = {};
    for (const item of resp.Items ?? []) {
      byTitle[item.title as string] = {
        prompt_id: item.prompt_id as string,
        content: item.content as string,
      };
    }

    const get = (key: PromptKey) => byTitle[PROMPT_TITLES[key]] ?? { prompt_id: "", content: "" };

    return {
      config: {
        baseSystem: get("baseSystem").content,
        clinicInfo: get("clinicInfo").content,
        products: parseProducts(get("products").content),
        promotions: parsePromotions(get("promotions").content),
        prepTips: parsePrepTips(get("prepTips").content),
      },
      promptIds: {
        baseSystem: get("baseSystem").prompt_id,
        clinicInfo: get("clinicInfo").prompt_id,
        products: get("products").prompt_id,
        promotions: get("promotions").prompt_id,
        prepTips: get("prepTips").prompt_id,
      },
    };
  },
);

export const savePromptsToDynamo = createServerFn({ method: "POST" })
  .inputValidator(saveInputSchema)
  .handler(async ({ data }): Promise<SaveResult> => {
    const client = makeClient();
    const now = new Date().toISOString().replace("T", " ").split(".")[0];

    const result = await savePromptSections(data, ({ promptId, content }) =>
      client.send(
        new UpdateCommand(
          buildUpdateInput({ table: TABLE(), agentId: AGENT_ID(), promptId, content, now }),
        ),
      ),
    );
    if (!result.ok) {
      // Server-side log only; the browser gets section names, never raw AWS errors.
      console.error("[prompt-admin] partial save", {
        skipped: result.skipped,
        failed: result.failed,
      });
    }
    // The backend Lambdas cache prompts for 30 s, so edits go live within that window.
    return result;
  });
