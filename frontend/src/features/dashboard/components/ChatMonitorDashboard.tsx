import { useMemo, useState, useEffect, useRef } from "react";
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  BarChart,
  Bar,
  CartesianGrid,
  ReferenceLine,
} from "recharts";
import {
  fetchConversations,
  fetchMessages,
  fetchTotals,
  toggleBotEnabled,
  type Conversation,
  type Message,
} from "@/features/dashboard/api";
import { StatCard } from "@/features/dashboard/components/StatCard";
import { SectionCard } from "@/features/dashboard/components/SectionCard";
import { JourneyFlow } from "@/features/dashboard/components/JourneyFlow";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import { toast } from "sonner";
import { SITE } from "@/config/site";

const fmtTHB = (n: number) =>
  new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(n);

const fmtDatetime = (ts: string) => {
  if (!ts) return "";
  const dd = ts.slice(8, 10),
    mm = ts.slice(5, 7),
    yyyy = ts.slice(0, 4),
    hhmm = ts.slice(11, 16);
  return `${dd}/${mm}/${yyyy} ${hhmm}`;
};

const displayName = (name: string, source: string) => {
  const prefix = source ? source.charAt(0).toUpperCase() + source.slice(1).toLowerCase() : "";
  return prefix ? `${prefix} - ${name}` : name;
};

// Chart palette
const C = {
  blue: "oklch(0.62 0.13 220)",
  mint: "oklch(0.72 0.12 175)",
  success: "oklch(0.68 0.14 155)",
  failure: "oklch(0.72 0.16 50)",
  rose: "oklch(0.70 0.14 15)",
  violet: "oklch(0.62 0.14 295)",
  amber: "oklch(0.78 0.15 75)",
  muted: "oklch(0.85 0.01 230)",
};

const STAGE_COLORS: Record<string, string> = {
  Inquired: C.blue,
  Qualified: C.mint,
  Negotiation: C.amber,
  "Booking Intent": C.violet,
  "Closed (Success)": C.success,
  "Closed (Lost)": C.rose,
};

type TooltipEntry = { name?: string; value?: number | string; color?: string; fill?: string };
type TooltipProps = { active?: boolean; payload?: TooltipEntry[]; label?: string | number };

function CustomTooltip({ active, payload, label }: TooltipProps) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-border bg-card px-3 py-2 text-xs shadow-[var(--shadow-elevated)]">
      {label && <div className="mb-1 font-semibold text-foreground">{label}</div>}
      {payload.map((p, i) => (
        <div key={i} className="flex items-center gap-2">
          <span className="h-2 w-2 rounded-full" style={{ background: p.color || p.fill }} />
          <span className="text-muted-foreground">{p.name}:</span>
          <span className="font-medium text-foreground">
            {typeof p.value === "number" ? p.value.toLocaleString() : p.value}
          </span>
        </div>
      ))}
    </div>
  );
}

type SourceFilter = "all" | "facebook" | "line" | "instagram";
type StatusFilter =
  | "all"
  | "Inquired"
  | "Qualified"
  | "Negotiation"
  | "Booking Intent"
  | "Closed (Success)"
  | "Closed (Lost)";
type RangeFilter = "7d" | "14d" | "30d" | "all";

export function ChatMonitorDashboard() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [totals, setTotals] = useState({
    conversations: 0,
    messages: 0,
    successCount: 0,
    revenue: 0,
  });
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [lastRefresh, setLastRefresh] = useState<Date | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadData = async (silent = false) => {
    try {
      if (!silent) setLoading(true);
      else setRefreshing(true);
      const [convData, msgData, totalData] = await Promise.all([
        fetchConversations(),
        fetchMessages(),
        fetchTotals(),
      ]);
      setConversations(convData);
      setMessages(msgData);
      setTotals(totalData);
      setLastRefresh(new Date());
    } catch (err) {
      if (!silent) setError(err instanceof Error ? err.message : "Failed to load data");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    loadData();
    const id = setInterval(() => loadData(true), 60_000);
    return () => clearInterval(id);
  }, []);

  const [selectedConv, setSelectedConv] = useState<string>("");
  const [botOverrides, setBotOverrides] = useState<Record<string, boolean>>({});
  const [source, setSource] = useState<SourceFilter>("all");
  const [statusF, setStatusF] = useState<StatusFilter>("all");
  const [range, setRange] = useState<RangeFilter>("all");
  const [query, setQuery] = useState("");
  const [product, setProduct] = useState<string>("all");
  const [pain, setPain] = useState<string>("all");

  // Set selectedConv when conversations load
  useEffect(() => {
    if (conversations.length > 0 && !selectedConv) {
      setSelectedConv(conversations[0].conversation_id);
    }
  }, [conversations, selectedConv]);

  const [nowMs, setNowMs] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNowMs(Date.now()), 60_000);
    return () => clearInterval(id);
  }, []);

  // Fix 1: include `conversations` in deps so filter recomputes after async load
  const filtered = useMemo(() => {
    const days = range === "7d" ? 7 : range === "14d" ? 14 : range === "30d" ? 30 : 9999;
    const cutoff = nowMs - days * 86400000;
    const q = query.trim().toLowerCase();
    return conversations.filter((c) => {
      if (source !== "all" && c.lead_source !== source) return false;
      if (statusF !== "all" && c.status !== statusF) return false;
      if (product !== "all" && !c.product_interest_tags.includes(product)) return false;
      if (pain !== "all" && !c.customer_pain_points.includes(pain)) return false;
      const t = new Date(c.session_start_time).getTime();
      if (t < cutoff) return false;
      if (q) {
        const hay =
          `${c.customer_name} ${c.conversation_id} ${c.product_interest_tags.join(" ")} ${c.customer_pain_points.join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [conversations, source, statusF, range, query, product, pain, nowMs]);

  // Fix 3: derive filter options from actual DB data
  const statusOptions = useMemo(
    () => [...new Set(conversations.map((c) => c.status))].sort(),
    [conversations],
  );
  const productOptions = useMemo(
    () => [...new Set(conversations.flatMap((c) => c.product_interest_tags))].sort(),
    [conversations],
  );
  const painOptions = useMemo(
    () => [...new Set(conversations.flatMap((c) => c.customer_pain_points))].sort(),
    [conversations],
  );

  const fTotals = useMemo(() => {
    const filteredIds = new Set(filtered.map((c) => c.conversation_id));
    return {
      conversations: filtered.length,
      messages: messages.filter((m) => filteredIds.has(m.conversation_id)).length,
      successCount: filtered.filter((c) => c.is_converted === "success").length,
      revenue: filtered.reduce((s, c) => s + c.revenue_value, 0),
    };
  }, [filtered, messages]);
  const fConvRate = fTotals.conversations ? fTotals.successCount / fTotals.conversations : 0;

  // Compare current period vs equally-long prior period for trend badges
  const trends = useMemo(() => {
    const days = range === "7d" ? 7 : range === "14d" ? 14 : range === "30d" ? 30 : null;
    if (!days) return { convRate: null, revenue: null };
    const periodMs = days * 86400000;
    const cutoff = nowMs - periodMs;
    const prevCutoff = cutoff - periodMs;
    const prev = conversations.filter((c) => {
      const t = new Date(c.session_start_time).getTime();
      return t >= prevCutoff && t < cutoff;
    });
    const prevRate = prev.length
      ? prev.filter((c) => c.is_converted === "success").length / prev.length
      : 0;
    const prevRevenue = prev.reduce((s, c) => s + c.revenue_value, 0);
    const rateDiff = fConvRate - prevRate;
    const revDiff = fTotals.revenue - prevRevenue;
    const fmt = (n: number) => `${n >= 0 ? "+" : ""}${(n * 100).toFixed(1)}%`;
    const fmtRev = (n: number) =>
      `${n >= 0 ? "+" : "-"}฿${Math.abs(Math.round(n)).toLocaleString()}`;
    return {
      convRate: { value: fmt(rateDiff), positive: rateDiff >= 0 },
      revenue: { value: fmtRev(revDiff), positive: revDiff >= 0 },
    };
  }, [conversations, fConvRate, fTotals.revenue, nowMs, range]);

  const getBotEnabled = (conv: Conversation) =>
    conv.conversation_id in botOverrides ? botOverrides[conv.conversation_id] : conv.bot_enabled;

  const handleBotToggle = async (conv: Conversation, enabled: boolean) => {
    setBotOverrides((prev) => ({ ...prev, [conv.conversation_id]: enabled }));
    try {
      await toggleBotEnabled(conv.conversation_id, enabled);
      toast.success(`Bot ${enabled ? "เปิด" : "ปิด"}แล้ว`, {
        description: `Conversation ${conv.conversation_id}`,
      });
    } catch (err) {
      console.error("[bot-toggle] failed for", conv.conversation_id, err);
      setBotOverrides((prev) => ({ ...prev, [conv.conversation_id]: !enabled }));
      toast.error("ไม่สามารถเปลี่ยนสถานะ Bot ได้", {
        description: err instanceof Error ? err.message : "กรุณาลองใหม่อีกครั้ง",
      });
    }
  };

  const resetFilters = () => {
    setSource("all");
    setStatusF("all");
    setRange("all");
    setQuery("");
    setProduct("all");
    setPain("all");
    setSelectedConv("");
  };
  const activeFilterCount =
    (source !== "all" ? 1 : 0) +
    (statusF !== "all" ? 1 : 0) +
    (range !== "all" ? 1 : 0) +
    (query ? 1 : 0) +
    (product !== "all" ? 1 : 0) +
    (pain !== "all" ? 1 : 0);

  // ===== Aggregations =====
  const funnel = useMemo(() => {
    const stages = [
      "Inquired",
      "Qualified",
      "Negotiation",
      "Booking Intent",
      "Closed (Success)",
    ] as const;
    return stages.map((s) => ({
      stage: s,
      count: filtered.filter((c) => c.status_journey.includes(s)).length,
    }));
  }, [filtered]);

  const trend = useMemo(() => {
    const byDay = new Map<
      string,
      { date: string; success: number; failure: number; revenue: number }
    >();
    filtered.forEach((c) => {
      const d = c.session_start_time.slice(5, 10);
      const cur = byDay.get(d) ?? { date: d, success: 0, failure: 0, revenue: 0 };
      if (c.is_converted === "success") {
        cur.success++;
        cur.revenue += c.revenue_value;
      } else cur.failure++;
      byDay.set(d, cur);
    });
    return Array.from(byDay.values()).sort((a, b) => a.date.localeCompare(b.date));
  }, [filtered]);

  const platforms = useMemo(() => {
    const m = new Map<string, { platform: string; success: number; failure: number }>();
    filtered.forEach((c) => {
      const cur = m.get(c.lead_source) ?? { platform: c.lead_source, success: 0, failure: 0 };
      if (c.is_converted === "success") cur.success++;
      else cur.failure++;
      m.set(c.lead_source, cur);
    });
    return Array.from(m.values()).sort((a, b) => b.success + b.failure - (a.success + a.failure));
  }, [filtered]);

  const products = useMemo(() => {
    const m = new Map<string, { product: string; success: number; failure: number }>();
    filtered.forEach((c) => {
      c.product_interest_tags.forEach((p) => {
        const cur = m.get(p) ?? { product: p, success: 0, failure: 0 };
        if (c.is_converted === "success") cur.success++;
        else cur.failure++;
        m.set(p, cur);
      });
    });
    return Array.from(m.values()).sort((a, b) => b.success + b.failure - (a.success + a.failure));
  }, [filtered]);

  const painPoints = useMemo(() => {
    const m = new Map<string, { pain: string; success: number; failure: number }>();
    filtered.forEach((c) => {
      c.customer_pain_points.forEach((p) => {
        const cur = m.get(p) ?? { pain: p, success: 0, failure: 0 };
        if (c.is_converted === "success") cur.success++;
        else cur.failure++;
        m.set(p, cur);
      });
    });
    return Array.from(m.values()).sort((a, b) => b.success + b.failure - (a.success + a.failure));
  }, [filtered]);

  const stageDuration = useMemo(() => {
    const stages = [
      "Inquired",
      "Qualified",
      "Negotiation",
      "Booking Intent",
      "Closed (Success)",
    ] as const;
    return stages.map((stage) => {
      const convs = filtered.filter(
        (c) => c.status_journey.includes(stage) && c.handling_time_total > 0,
      );
      const avg =
        convs.length > 0
          ? Math.round(convs.reduce((s, c) => s + c.handling_time_total, 0) / convs.length)
          : 0;
      return { stage: stage === "Closed (Success)" ? "Closed" : stage, min: avg };
    });
  }, [filtered]);

  const journey = useMemo(() => {
    const startStages = [
      {
        key: "pricing",
        label: "Pricing Inquiry",
        count: filtered.filter(
          (c) =>
            c.sub_status === "Pricing Inquiry" ||
            c.applied_sales_strategies.includes("Limited Time Offer"),
        ).length,
        color: C.blue,
      },
      {
        key: "product",
        label: "Product Inquiry",
        count: filtered.filter((c) => c.product_interest_tags.length > 0).length,
        color: C.mint,
      },
      {
        key: "complaint",
        label: "Complaint / Feedback",
        count: filtered.filter(
          (c) => c.is_user_ghosting || c.is_agent_ghosting || c.status === "Closed (Lost)",
        ).length,
        color: C.rose,
      },
    ];
    const middleStages = [
      { key: "inquired", label: "Inquired", count: funnel[0].count, color: C.blue },
      { key: "qualified", label: "Qualified", count: funnel[1].count, color: C.mint },
      { key: "negotiation", label: "Negotiation", count: funnel[2].count, color: C.amber },
      { key: "booking", label: "Booking Intent", count: funnel[3].count, color: C.violet },
    ];
    const endStages = [
      { key: "success", label: "Closed (Success)", count: funnel[4].count, color: C.success },
      {
        key: "deposit",
        label: "Pending Deposit",
        count: filtered.filter((c) => c.sub_status === "Pending Deposit").length,
        color: C.violet,
      },
      {
        key: "lost",
        label: "Closed (Lost)",
        count: filtered.filter((c) => c.status === "Closed (Lost)").length,
        color: C.rose,
      },
    ];
    return { startStages, middleStages, endStages };
  }, [funnel, filtered]);

  // Chats waiting for admin response — is_agent_ghosting = true
  const waiting = useMemo(() => {
    const now = Date.now();
    // Track last message per conversation (any role) for wait time + preview
    const lastMsgByConv = new Map<string, { ts: number; message: string; role: string }>();
    messages.forEach((m) => {
      const ts = new Date(m.timestamp).getTime();
      if (isNaN(ts)) return;
      const prev = lastMsgByConv.get(m.conversation_id);
      if (!prev || ts > prev.ts) {
        lastMsgByConv.set(m.conversation_id, { ts, message: m.message || "", role: m.role });
      }
    });
    return filtered
      .filter((c) => c.is_agent_ghosting)
      .map((c) => {
        const last = lastMsgByConv.get(c.conversation_id);
        const lastTs = last?.ts ?? Date.now();
        const waitMin = Math.max(1, Math.round((now - lastTs) / 60000));
        return { conv: c, lastMessage: last?.message ?? "", lastRole: last?.role ?? "", waitMin };
      })
      .sort((a, b) => b.waitMin - a.waitMin);
  }, [filtered, messages]);

  const selected = conversations.find((c) => c.conversation_id === selectedConv);
  const selectedMessages = messages.filter((m) => m.conversation_id === selectedConv);

  const msgScrollRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (msgScrollRef.current) {
      msgScrollRef.current.scrollTop = msgScrollRef.current.scrollHeight;
    }
  }, [selectedConv, selectedMessages.length]);

  if (loading) return <div className="flex items-center justify-center h-screen">Loading...</div>;
  if (error)
    return (
      <div className="flex items-center justify-center h-screen text-red-500">Error: {error}</div>
    );
  if (conversations.length === 0)
    return <div className="flex items-center justify-center h-screen">No data available</div>;

  return (
    <div className="min-h-screen bg-[var(--surface-sunken)]">
      {/* Header */}
      <header className="border-b border-border bg-card/80 backdrop-blur">
        <div className="mx-auto flex max-w-[1400px] items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[image:var(--gradient-primary)] text-primary-foreground shadow-[var(--shadow-card)]">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                className="h-5 w-5"
                stroke="currentColor"
                strokeWidth={2.2}
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M3 12c0-4.97 4.03-9 9-9s9 4.03 9 9-4.03 9-9 9c-1.6 0-3.1-.42-4.4-1.15L3 21l1.15-4.6A8.96 8.96 0 0 1 3 12Z"
                />
              </svg>
            </div>
            <div>
              <h1 className="font-display text-lg font-semibold tracking-tight text-foreground">
                Chat Monitor — <span className="text-primary">{SITE.clinicName}</span>
              </h1>
              <p className="text-xs text-muted-foreground">
                Conversation Intelligence · Lead Conversion Dashboard
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            {lastRefresh && (
              <span className="text-[11px] text-muted-foreground">
                Updated{" "}
                {lastRefresh.toLocaleTimeString("th-TH", { hour: "2-digit", minute: "2-digit" })}
              </span>
            )}
            <button
              onClick={() => loadData(true)}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 rounded-full border border-border bg-background px-3 py-1.5 hover:bg-muted disabled:opacity-50"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                className={cn("h-3.5 w-3.5", refreshing && "animate-spin")}
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"
                />
              </svg>
              {refreshing ? "Refreshing…" : "Refresh"}
            </button>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-background px-3 py-1.5">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-success" />
              Live · {range === "all" ? "All time" : `Last ${range}`}
            </span>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1400px] space-y-6 px-6 py-6">
        {/* Filter bar */}
        <section className="rounded-2xl border border-border bg-card p-3 shadow-[var(--shadow-card)]">
          <div className="flex flex-wrap items-center gap-2">
            <div className="mr-1 flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                className="h-4 w-4"
              >
                <path strokeLinecap="round" strokeLinejoin="round" d="M3 6h18M6 12h12M10 18h4" />
              </svg>
              Filters
              {activeFilterCount > 0 && (
                <span className="rounded-full bg-primary/10 px-1.5 py-0.5 text-[10px] font-bold text-primary">
                  {activeFilterCount}
                </span>
              )}
            </div>

            <FilterGroup label="Source">
              {(
                [
                  { v: "all", l: "All" },
                  { v: "facebook", l: "Facebook" },
                  { v: "line", l: "LINE" },
                  { v: "instagram", l: "Instagram" },
                ] as const
              ).map((o) => (
                <FilterChip key={o.v} active={source === o.v} onClick={() => setSource(o.v)}>
                  {o.l}
                </FilterChip>
              ))}
            </FilterGroup>

            <FilterGroup label="Range">
              {(
                [
                  { v: "7d", l: "7d" },
                  { v: "14d", l: "14d" },
                  { v: "30d", l: "30d" },
                  { v: "all", l: "All" },
                ] as const
              ).map((o) => (
                <FilterChip key={o.v} active={range === o.v} onClick={() => setRange(o.v)}>
                  {o.l}
                </FilterChip>
              ))}
            </FilterGroup>

            <div className="flex items-center gap-1.5">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                Status
              </span>
              <select
                value={statusF}
                onChange={(e) => setStatusF(e.target.value as StatusFilter)}
                className="rounded-lg border border-input bg-background px-2.5 py-1.5 text-xs font-medium text-foreground outline-none ring-ring focus:ring-2"
              >
                <option value="all">All statuses</option>
                {statusOptions.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-center gap-1.5">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                Product
              </span>
              <select
                value={product}
                onChange={(e) => setProduct(e.target.value)}
                className="rounded-lg border border-input bg-background px-2.5 py-1.5 text-xs font-medium text-foreground outline-none ring-ring focus:ring-2"
              >
                <option value="all">All products</option>
                {productOptions.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-center gap-1.5">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                Pain
              </span>
              <select
                value={pain}
                onChange={(e) => setPain(e.target.value)}
                className="max-w-[180px] rounded-lg border border-input bg-background px-2.5 py-1.5 text-xs font-medium text-foreground outline-none ring-ring focus:ring-2"
              >
                <option value="all">All pain points</option>
                {painOptions.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            </div>

            <div className="relative ml-auto flex items-center">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-muted-foreground"
              >
                <circle cx="11" cy="11" r="7" />
                <path strokeLinecap="round" d="m21 21-3.5-3.5" />
              </svg>
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search name, product, pain…"
                className="w-56 rounded-lg border border-input bg-background py-1.5 pl-8 pr-3 text-xs text-foreground outline-none placeholder:text-muted-foreground/70 focus:ring-2 focus:ring-ring"
              />
            </div>

            {activeFilterCount > 0 && (
              <button
                onClick={resetFilters}
                className="rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs font-medium text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                Reset
              </button>
            )}
          </div>
          <p className="mt-2 px-1 text-[11px] text-muted-foreground">
            Showing <span className="font-semibold text-foreground">{filtered.length}</span> of{" "}
            {totals.conversations} conversations
          </p>
        </section>

        {/* KPIs */}
        <section className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <StatCard
            label="Total Conversations"
            value={fTotals.conversations}
            hint={`${fTotals.messages} messages`}
            accent="blue"
            icon={
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                className="h-5 w-5"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"
                />
              </svg>
            }
          />
          <StatCard
            label="Conversion Rate"
            value={`${(fConvRate * 100).toFixed(1)}%`}
            hint={`${fTotals.successCount} of ${fTotals.conversations} closed`}
            trend={trends.convRate ?? undefined}
            accent="mint"
            icon={
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                className="h-5 w-5"
              >
                <path strokeLinecap="round" strokeLinejoin="round" d="M3 17l6-6 4 4 8-8M14 7h7v7" />
              </svg>
            }
          />
          <StatCard
            label="Revenue (THB)"
            value={`฿${fmtTHB(fTotals.revenue)}`}
            hint="Closed deals in range"
            trend={trends.revenue ?? undefined}
            accent="violet"
            icon={
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                className="h-5 w-5"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M12 1v22M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"
                />
              </svg>
            }
          />
          <StatCard
            label="Awaiting Reply"
            value={waiting.length}
            hint="Chats waiting for admin"
            trend={{
              value:
                waiting.filter((w) => w.waitMin > 30).length > 0
                  ? `${waiting.filter((w) => w.waitMin > 30).length} >30m`
                  : "On track",
              positive: waiting.filter((w) => w.waitMin > 30).length === 0,
            }}
            accent="amber"
            icon={
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                className="h-5 w-5"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M12 8v4l3 2m6-2a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z"
                />
              </svg>
            }
          />
        </section>

        {/* Funnel + Trend */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <SectionCard
            title="Conversion Funnel"
            subtitle="Drop-off across customer journey stages"
            className="lg:col-span-1"
          >
            <div className="space-y-2">
              {funnel.map((f, i) => {
                const max = funnel[0].count || 1;
                const pct = (f.count / max) * 100;
                const drop =
                  i === 0 || !funnel[i - 1].count
                    ? 0
                    : ((funnel[i - 1].count - f.count) / funnel[i - 1].count) * 100;
                return (
                  <div key={f.stage} className="group">
                    <div className="mb-1 flex items-center justify-between text-xs">
                      <span className="font-medium text-foreground">{f.stage}</span>
                      <span className="text-muted-foreground">
                        {f.count}{" "}
                        {i > 0 && <span className="ml-1 text-rose-500">−{drop.toFixed(0)}%</span>}
                      </span>
                    </div>
                    <div className="h-9 overflow-hidden rounded-lg bg-muted">
                      <div
                        className="flex h-full items-center justify-end rounded-lg px-3 text-xs font-semibold text-white transition-all"
                        style={{
                          width: `${pct}%`,
                          background: STAGE_COLORS[f.stage],
                        }}
                      >
                        {((f.count / totals.conversations) * 100).toFixed(0)}%
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </SectionCard>

          <SectionCard
            title="Revenue & Conversion Trend"
            subtitle="Daily success vs failure with target line"
            className="lg:col-span-2"
            action={
              <div className="flex gap-1.5 text-xs">
                <span className="inline-flex items-center gap-1.5 rounded-full bg-success/10 px-2.5 py-1 font-medium text-success">
                  <span className="h-1.5 w-1.5 rounded-full bg-success" /> Success
                </span>
                <span className="inline-flex items-center gap-1.5 rounded-full bg-[oklch(0.95_0.06_50)] px-2.5 py-1 font-medium text-[oklch(0.50_0.18_50)]">
                  <span className="h-1.5 w-1.5 rounded-full" style={{ background: C.failure }} />{" "}
                  Failure
                </span>
              </div>
            }
          >
            <ResponsiveContainer width="100%" height={260}>
              <AreaChart data={trend}>
                <defs>
                  <linearGradient id="gradSuccess" x1="0" x2="0" y1="0" y2="1">
                    <stop offset="0%" stopColor={C.success} stopOpacity={0.4} />
                    <stop offset="100%" stopColor={C.success} stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="gradFailure" x1="0" x2="0" y1="0" y2="1">
                    <stop offset="0%" stopColor={C.failure} stopOpacity={0.3} />
                    <stop offset="100%" stopColor={C.failure} stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid
                  strokeDasharray="3 3"
                  stroke="oklch(0.92 0.01 230)"
                  vertical={false}
                />
                <XAxis dataKey="date" stroke="oklch(0.55 0.03 240)" fontSize={11} />
                <YAxis stroke="oklch(0.55 0.03 240)" fontSize={11} />
                <Tooltip content={<CustomTooltip />} />
                <ReferenceLine
                  y={3}
                  stroke={C.amber}
                  strokeDasharray="4 4"
                  label={{
                    value: "target",
                    fill: C.amber,
                    fontSize: 10,
                    position: "insideTopRight",
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="success"
                  name="Success"
                  stroke={C.success}
                  strokeWidth={2.5}
                  fill="url(#gradSuccess)"
                />
                <Area
                  type="monotone"
                  dataKey="failure"
                  name="Failure"
                  stroke={C.failure}
                  strokeWidth={2.5}
                  fill="url(#gradFailure)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </SectionCard>
        </div>

        {/* Customer Journey */}
        <SectionCard
          title="Customer Journey & Conversion Path"
          subtitle="Flow of conversations from start to close"
        >
          <JourneyFlow
            start={journey.startStages}
            middle={journey.middleStages}
            end={journey.endStages}
          />

          {/* Time duration tiles */}
          <div className="mt-6">
            <h3 className="mb-3 text-sm font-semibold text-foreground">
              Time Duration in Stage (avg minutes)
            </h3>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
              {stageDuration.map((s, i) => {
                const colors = [C.blue, C.mint, C.amber, C.violet, C.success];
                return (
                  <div
                    key={s.stage}
                    className="rounded-xl border border-border p-4 text-center"
                    style={{
                      background: `linear-gradient(135deg, ${colors[i]}22, ${colors[i]}08)`,
                    }}
                  >
                    <p className="text-xs font-medium text-muted-foreground">{s.stage}</p>
                    <p
                      className="mt-1 font-display text-2xl font-bold"
                      style={{ color: colors[i] }}
                    >
                      {s.min}
                    </p>
                  </div>
                );
              })}
            </div>
          </div>
        </SectionCard>

        {/* Pain points + Products + Platform */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <SectionCard title="Customer Pain Points" subtitle="Most common skin concerns by outcome">
            <div className="overflow-y-auto" style={{ maxHeight: 320 }}>
              <div style={{ height: Math.max(280, painPoints.length * 28) }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={painPoints}
                    layout="vertical"
                    margin={{ left: 8, right: 16, top: 4, bottom: 4 }}
                  >
                    <CartesianGrid
                      strokeDasharray="3 3"
                      stroke="oklch(0.92 0.01 230)"
                      horizontal={false}
                    />
                    <XAxis type="number" stroke="oklch(0.55 0.03 240)" fontSize={11} />
                    <YAxis
                      dataKey="pain"
                      type="category"
                      stroke="oklch(0.55 0.03 240)"
                      fontSize={11}
                      width={140}
                    />
                    <Tooltip
                      content={<CustomTooltip />}
                      cursor={{ fill: "oklch(0.95 0.01 230)" }}
                    />
                    <Bar
                      dataKey="success"
                      name="Success"
                      stackId="a"
                      fill={C.success}
                      radius={[0, 0, 0, 0]}
                    />
                    <Bar
                      dataKey="failure"
                      name="Failure"
                      stackId="a"
                      fill={C.failure}
                      radius={[0, 4, 4, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </SectionCard>

          <SectionCard title="Product Demand & Success Rate" subtitle="Interest by product, ranked">
            <div className="overflow-y-auto" style={{ maxHeight: 320 }}>
              <div style={{ height: Math.max(280, products.length * 28) }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={products}
                    layout="vertical"
                    margin={{ left: 8, right: 16, top: 4, bottom: 4 }}
                  >
                    <CartesianGrid
                      strokeDasharray="3 3"
                      stroke="oklch(0.92 0.01 230)"
                      horizontal={false}
                    />
                    <XAxis type="number" stroke="oklch(0.55 0.03 240)" fontSize={11} />
                    <YAxis
                      dataKey="product"
                      type="category"
                      stroke="oklch(0.55 0.03 240)"
                      fontSize={11}
                      width={120}
                    />
                    <Tooltip
                      content={<CustomTooltip />}
                      cursor={{ fill: "oklch(0.95 0.01 230)" }}
                    />
                    <Bar dataKey="success" name="Success" stackId="a" fill={C.success} />
                    <Bar
                      dataKey="failure"
                      name="Failure"
                      stackId="a"
                      fill={C.failure}
                      radius={[0, 4, 4, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </SectionCard>

          <SectionCard title="Platform Breakdown" subtitle="Conversations by lead source">
            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={platforms}>
                <CartesianGrid
                  strokeDasharray="3 3"
                  stroke="oklch(0.92 0.01 230)"
                  vertical={false}
                />
                <XAxis dataKey="platform" stroke="oklch(0.55 0.03 240)" fontSize={11} />
                <YAxis stroke="oklch(0.55 0.03 240)" fontSize={11} />
                <Tooltip content={<CustomTooltip />} cursor={{ fill: "oklch(0.95 0.01 230)" }} />
                <Bar
                  dataKey="success"
                  name="Success"
                  stackId="a"
                  fill={C.success}
                  radius={[0, 0, 0, 0]}
                />
                <Bar
                  dataKey="failure"
                  name="Failure"
                  stackId="a"
                  fill={C.failure}
                  radius={[6, 6, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </SectionCard>
        </div>

        {/* Interaction Logs + Risk */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <SectionCard
            title="Interaction Logs"
            subtitle="Drill into the message history of any conversation"
            className="lg:col-span-2 flex flex-col h-[700px]"
            action={
              <select
                value={selectedConv}
                onChange={(e) => setSelectedConv(e.target.value)}
                className="rounded-lg border border-input bg-background px-3 py-1.5 text-xs font-medium text-foreground outline-none ring-ring focus:ring-2"
              >
                {(filtered.length ? filtered : conversations).slice(0, 50).map((c) => (
                  <option key={c.conversation_id} value={c.conversation_id}>
                    {displayName(c.customer_name, c.lead_source)}
                  </option>
                ))}
              </select>
            }
          >
            {selected && (
              <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-5">
                <MetaTile label="Status" value={selected.status} />
                <MetaTile label="Sub-status" value={selected.sub_status} />
                <MetaTile
                  label="Converted"
                  value={
                    <span
                      className={cn(
                        "uppercase font-semibold",
                        selected.is_converted === "success" ? "text-success" : "text-destructive",
                      )}
                    >
                      {selected.is_converted}
                    </span>
                  }
                />
                <MetaTile
                  label="Sentiment"
                  value={
                    <span className="inline-flex items-center gap-1.5">
                      <SentimentDot score={selected.sentiment_score} />
                      {selected.sentiment_score.toFixed(2)}
                    </span>
                  }
                />
                <MetaTile
                  label="Bot Status"
                  value={
                    <span className="inline-flex items-center gap-2">
                      <Switch
                        checked={getBotEnabled(selected)}
                        onCheckedChange={(checked) => handleBotToggle(selected, checked)}
                      />
                      <span
                        className={cn(
                          "text-xs font-semibold",
                          getBotEnabled(selected) ? "text-success" : "text-destructive",
                        )}
                      >
                        {getBotEnabled(selected) ? "Active" : "Off"}
                      </span>
                    </span>
                  }
                />
              </div>
            )}

            <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-border">
              <table className="w-full text-xs">
                <thead className="bg-muted text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2 text-left font-medium">#</th>
                    <th className="px-3 py-2 text-left font-medium">Time</th>
                    <th className="px-3 py-2 text-left font-medium">Role</th>
                    <th className="px-3 py-2 text-left font-medium">Message</th>
                    <th className="px-3 py-2 text-left font-medium">Sub-status</th>
                  </tr>
                </thead>
              </table>
              <div className="min-h-0 flex-1 overflow-y-auto" ref={msgScrollRef}>
                <table className="w-full text-xs">
                  <tbody>
                    {selectedMessages.map((m, i) => (
                      <tr
                        key={m.message_id + i}
                        className="border-t border-border hover:bg-muted/50"
                      >
                        <td className="px-3 py-2 text-muted-foreground">{i + 1}</td>
                        <td className="whitespace-nowrap px-3 py-2 text-muted-foreground">
                          {fmtDatetime(m.timestamp)}
                        </td>
                        <td className="px-3 py-2">
                          <span
                            className={cn(
                              "rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase",
                              m.role === "Admin"
                                ? "bg-info/15 text-info"
                                : "bg-accent text-accent-foreground",
                            )}
                          >
                            {m.role}
                          </span>
                        </td>
                        <td className="max-w-[360px] px-3 py-2 text-foreground">
                          {m.message.trimStart().startsWith("<img") ? (
                            <span className="italic text-muted-foreground">[image]</span>
                          ) : (
                            <span className="line-clamp-3 break-words">{m.message}</span>
                          )}
                        </td>
                        <td className="px-3 py-2 text-muted-foreground">{m.sub_status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </SectionCard>

          <SectionCard
            title="Chats Waiting for Admin Response"
            subtitle={`${waiting.length} customer${waiting.length === 1 ? "" : "s"} expecting a reply`}
            className="lg:col-span-1 flex flex-col h-[700px]"
            action={
              <span className="inline-flex items-center gap-1.5 rounded-full bg-warning/15 px-2.5 py-1 text-[11px] font-medium text-[oklch(0.45_0.15_60)]">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[oklch(0.65_0.18_60)]" />
                Live queue
              </span>
            }
          >
            {waiting.length === 0 ? (
              <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-border py-10 text-center">
                <div className="mb-2 flex h-10 w-10 items-center justify-center rounded-full bg-success/15 text-success">
                  ✓
                </div>
                <p className="text-sm font-medium text-foreground">Inbox zero</p>
                <p className="text-xs text-muted-foreground">No chats waiting for a reply.</p>
              </div>
            ) : (
              <ul className="min-h-0 flex-1 space-y-2 overflow-y-auto pr-1">
                {waiting.map(({ conv: r, lastMessage, lastRole, waitMin }) => {
                  const urgency: "high" | "med" | "low" =
                    waitMin > 60 ? "high" : waitMin > 20 ? "med" : "low";
                  const urgencyStyles = {
                    high: "border-destructive/40 bg-destructive/5",
                    med: "border-[oklch(0.85_0.12_70)] bg-[oklch(0.98_0.04_70)]",
                    low: "border-border",
                  }[urgency];
                  const badge = {
                    high: (
                      <span className="rounded-full bg-destructive/10 px-2 py-0.5 text-[10px] font-semibold text-destructive">
                        ⏱ {waitMin}m
                      </span>
                    ),
                    med: (
                      <span className="rounded-full bg-warning/15 px-2 py-0.5 text-[10px] font-semibold text-[oklch(0.45_0.15_60)]">
                        ⏱ {waitMin}m
                      </span>
                    ),
                    low: (
                      <span className="rounded-full bg-success/10 px-2 py-0.5 text-[10px] font-semibold text-success">
                        ⏱ {waitMin}m
                      </span>
                    ),
                  }[urgency];
                  return (
                    <li
                      key={r.conversation_id}
                      className={cn(
                        "group rounded-xl border p-3 transition-colors hover:border-primary/40 hover:bg-muted/40",
                        urgencyStyles,
                      )}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="text-sm font-semibold text-foreground">
                            {displayName(r.customer_name, r.lead_source)}
                          </p>
                          <p className="mt-0.5 text-[11px] text-muted-foreground">
                            {r.status} · {r.lead_source}
                          </p>
                        </div>
                        {badge}
                      </div>
                      <p className="mt-2 max-h-[90px] overflow-y-auto rounded-md bg-background/60 p-2 text-[11px] text-foreground/80 whitespace-pre-wrap break-words">
                        {lastMessage ? (
                          <>
                            {lastRole === "Admin" && (
                              <span className="mr-1 font-semibold text-info">Bot:</span>
                            )}
                            <span className="italic">"{lastMessage}"</span>
                          </>
                        ) : (
                          <span className="text-muted-foreground">ไม่พบข้อความล่าสุด</span>
                        )}
                      </p>
                      <div className="mt-2 flex items-center justify-between gap-1.5">
                        <button
                          onClick={() => setSelectedConv(r.conversation_id)}
                          className="rounded-md bg-primary px-2.5 py-1 text-[10px] font-semibold text-primary-foreground transition-colors hover:bg-primary/90"
                        >
                          Reply now
                        </button>
                        <span className="inline-flex items-center gap-1.5">
                          <Switch
                            checked={getBotEnabled(r)}
                            onCheckedChange={(checked) => handleBotToggle(r, checked)}
                          />
                          <span
                            className={cn(
                              "text-[10px] font-semibold",
                              getBotEnabled(r) ? "text-success" : "text-destructive",
                            )}
                          >
                            {getBotEnabled(r) ? "Bot on" : "Bot off"}
                          </span>
                        </span>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </SectionCard>
        </div>

        <footer className="pt-4 pb-8 text-center text-xs text-muted-foreground">
          {SITE.clinicName} · Chat Monitor v1.0
        </footer>
      </main>
    </div>
  );
}

function MetaTile({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-border bg-muted/40 px-3 py-2">
      <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
        {label}
      </p>
      <div className="mt-0.5 text-sm font-medium text-foreground">{value}</div>
    </div>
  );
}

function SentimentDot({ score }: { score: number }) {
  const color = score >= 0.7 ? C.success : score >= 0.45 ? C.amber : C.failure;
  return <span className="h-2 w-2 rounded-full" style={{ background: color }} />;
}

function FilterGroup({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center gap-1.5">
      <span className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
        {label}
      </span>
      <div className="flex items-center gap-1 rounded-lg border border-border bg-muted/40 p-0.5">
        {children}
      </div>
    </div>
  );
}

function FilterChip({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      className={cn(
        "rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
        active
          ? "bg-card text-foreground shadow-sm ring-1 ring-border"
          : "text-muted-foreground hover:text-foreground",
      )}
    >
      {children}
    </button>
  );
}
