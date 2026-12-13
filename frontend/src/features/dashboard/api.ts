// Dashboard API client — reads CRM insights from the backend (GET /dashboard-data)
// and toggles the bot per conversation (POST /bot-controls).
const API_BASE = (import.meta.env.VITE_API_BASE ?? "").toString().trim().replace(/\/+$/, "");
const DASHBOARD_DATA_PATH = API_BASE ? `${API_BASE}/dashboard-data` : "/dashboard-data";
const BOT_CONTROLS_PATH = API_BASE ? `${API_BASE}/bot-controls` : "/bot-controls";

/** Raw conversation-level insight record as returned by GET /dashboard-data. */
type RawConversation = {
  conversation_id: string;
  session_start_time?: string;
  session_end_time?: string;
  handling_time_total?: number | string;
  lead_source?: string;
  customer_name?: string;
  status?: string;
  sub_status?: string;
  is_converted?: "success" | "failure";
  sentiment_score?: number | string;
  product_interest_tags?: string[];
  revenue_value?: number | string;
  customer_pain_points?: string[];
  price_sensitivity_level?: Conversation["price_sensitivity_level"];
  applied_sales_strategies?: string[];
  loss_risk_analysis?: string;
  conversion_success_drivers?: string;
  status_level_1?: string;
  status_level_2?: string;
  status_level_3?: string;
  status_level_4?: string;
  status_level_5?: string;
  is_user_ghosting?: boolean;
  is_agent_ghosting?: boolean;
  bot_enabled?: boolean;
};

/** Raw per-message insight record as returned by GET /dashboard-data. */
type RawMessage = {
  conversation_id: string;
  message_id: string;
  timestamp: string;
  role?: string;
  message?: string;
  sub_status?: string;
  handle_time?: number | string;
};

type DashboardData = { conversations: RawConversation[]; messages: RawMessage[] };

// Single in-flight request cache — prevents duplicate API calls within the same render cycle
let _inflight: Promise<DashboardData> | null = null;

async function fetchDashboardData(): Promise<DashboardData> {
  if (_inflight) return _inflight;
  _inflight = fetch(DASHBOARD_DATA_PATH, { credentials: "omit", cache: "no-store" })
    .then((res) => {
      if (!res.ok) throw new Error(`Failed to fetch dashboard data (${res.status})`);
      return res.json() as Promise<DashboardData>;
    })
    .finally(() => {
      _inflight = null;
    });
  return _inflight;
}

// Map notebook STATUS values → dashboard Status type
export function normaliseStatus(raw: string): Status {
  const map: Record<string, Status> = {
    Negotiating: "Negotiation",
    Booking: "Booking Intent",
    "Closed Win": "Closed (Success)",
    "Closed Lost": "Closed (Lost)",
    Observation: "Inquired",
  };
  return (map[raw] ?? raw) as Status;
}

// Map notebook SUB_STATUS values → dashboard SubStatus type
export function normaliseSubStatus(raw: string): SubStatus {
  const map: Record<string, SubStatus> = {
    Product: "Product Education",
    Pricing: "Pricing Inquiry",
    "Pain Point": "Pain Point Identified",
    Appointment: "Appointment Confirmed",
    Deposit: "Deposit Confirmed",
    Objection: "Objection Handling",
    Schedule: "Appointment Confirmed",
    Complaint: "Objection Handling",
  };
  return (map[raw] ?? (raw || "Greeting")) as SubStatus;
}

export async function fetchConversations(): Promise<Conversation[]> {
  const data = await fetchDashboardData();
  return data.conversations.map((c) => ({
    conversation_id: c.conversation_id,
    session_start_time: c.session_start_time || new Date().toISOString(),
    session_end_time: c.session_end_time || "",
    handling_time_total: Number(c.handling_time_total) || 0,
    lead_source: (["facebook", "line", "instagram"].includes(c.lead_source ?? "")
      ? c.lead_source
      : "facebook") as Conversation["lead_source"],
    customer_name: c.customer_name || "Unknown",
    status: normaliseStatus(c.status || "Inquired"),
    sub_status: normaliseSubStatus(c.sub_status || ""),
    is_converted: c.is_converted || "failure",
    sentiment_score: Math.max(0, Math.min(1, Number(c.sentiment_score) || 0)),
    product_interest_tags: c.product_interest_tags || [],
    revenue_value: Number(c.revenue_value) || 0,
    customer_pain_points: c.customer_pain_points || [],
    price_sensitivity_level: c.price_sensitivity_level || "Medium",
    applied_sales_strategies: c.applied_sales_strategies || [],
    loss_risk_analysis: c.loss_risk_analysis || "",
    conversion_success_drivers: c.conversion_success_drivers || "",
    status_journey: [
      c.status_level_1,
      c.status_level_2,
      c.status_level_3,
      c.status_level_4,
      c.status_level_5,
    ]
      .filter((s): s is string => Boolean(s))
      .map(normaliseStatus),
    is_user_ghosting: Boolean(c.is_user_ghosting),
    is_agent_ghosting: Boolean(c.is_agent_ghosting),
    bot_enabled: c.bot_enabled !== false, // default true when attribute is absent
  }));
}

export async function toggleBotEnabled(
  conversation_id: string,
  bot_enabled: boolean,
): Promise<void> {
  const res = await fetch(BOT_CONTROLS_PATH, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "omit",
    body: JSON.stringify({ conversation_id, bot_enabled }),
  });
  if (!res.ok) throw new Error(`Failed to update bot status (${res.status})`);
}

export async function fetchMessages(): Promise<Message[]> {
  const data = await fetchDashboardData();
  return data.messages.map((m) => ({
    conversation_id: m.conversation_id,
    message_id: m.message_id,
    timestamp: m.timestamp,
    // ETL may store "user"/"assistant"/"admin" or "Admin"/"Client" — normalise both
    role: m.role === "Admin" || m.role === "admin" || m.role === "assistant" ? "Admin" : "Client",
    message: m.message ?? "",
    sub_status: (m.sub_status || "Greeting") as SubStatus,
    handle_time: Number(m.handle_time) || 0,
  }));
}

export async function fetchTotals() {
  const data = await fetchDashboardData();
  const conversations = data.conversations;
  return {
    conversations: conversations.length,
    messages: data.messages.length,
    successCount: conversations.filter((c) => c.is_converted === "success").length,
    revenue: conversations.reduce((s, c) => s + (Number(c.revenue_value) || 0), 0),
  };
}

export type Status =
  | "Inquired"
  | "Qualified"
  | "Negotiation"
  | "Booking Intent"
  | "Closed (Success)"
  | "Closed (Lost)";

export type SubStatus =
  | "Greeting"
  | "Product Education"
  | "Pricing Inquiry"
  | "Promotion Offering"
  | "Consultation Discovery"
  | "Pain Point Identified"
  | "Appointment Confirmed"
  | "Deposit Confirmed"
  | "Pending Deposit"
  | "Ghosting"
  | "Objection Handling";

export type Conversation = {
  conversation_id: string;
  session_start_time: string;
  session_end_time: string;
  handling_time_total: number; // minutes
  lead_source: "facebook" | "line" | "instagram";
  customer_name: string;
  status: Status;
  sub_status: SubStatus;
  is_converted: "success" | "failure";
  sentiment_score: number;
  product_interest_tags: string[];
  revenue_value: number;
  customer_pain_points: string[];
  price_sensitivity_level: "Low" | "Medium" | "High";
  applied_sales_strategies: string[];
  loss_risk_analysis: string;
  conversion_success_drivers: string;
  status_journey: Status[];
  is_user_ghosting: boolean;
  is_agent_ghosting: boolean;
  bot_enabled: boolean;
};

export type Message = {
  conversation_id: string;
  message_id: string;
  timestamp: string;
  role: "Admin" | "Client";
  message: string;
  sub_status: SubStatus;
  handle_time: number;
};
