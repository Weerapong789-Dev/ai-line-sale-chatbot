import { createFileRoute } from "@tanstack/react-router";
import { useState, useEffect, useCallback } from "react";
import { toast } from "sonner";
import {
  Sparkles,
  FileText,
  Building2,
  Package,
  BadgePercent,
  ListChecks,
  CloudUpload,
  RefreshCw,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ProductsEditor } from "@/features/prompt-admin/components/ProductsEditor";
import { PromotionsEditor } from "@/features/prompt-admin/components/PromotionsEditor";
import { PrepTipsEditor } from "@/features/prompt-admin/components/PrepTipsEditor";
import { loadPromptsFromDynamo, savePromptsToDynamo } from "@/features/prompt-admin/server";
import type { LoadedPrompts } from "@/features/prompt-admin/server";
import type { PromptConfig } from "@/features/prompt-admin/types";
import { PROMPT_TITLES, type PromptKey } from "@/features/prompt-admin/serializers";
import { EMPTY_CONFIG } from "@/features/prompt-admin/types";
import { SITE } from "@/config/site";

export const Route = createFileRoute("/admin")({
  head: () => ({
    meta: [
      { title: `${SITE.clinicName} — Prompt Admin` },
      { name: "description", content: "Edit AI prompt config stored in DynamoDB." },
    ],
  }),
  component: AdminPage,
});

type Section = "system" | "clinic" | "products" | "promos" | "prep";

const SECTIONS: { id: Section; label: string; icon: typeof FileText; desc: string }[] = [
  { id: "system", label: "System Prompt", icon: FileText, desc: "บุคลิก & กฎ" },
  { id: "clinic", label: "Clinic Info", icon: Building2, desc: "ที่ตั้ง & ติดต่อ" },
  { id: "products", label: "Products", icon: Package, desc: "บริการ & ราคา" },
  { id: "promos", label: "Promotions", icon: BadgePercent, desc: "โปรโมชัน" },
  { id: "prep", label: "Prep Tips", icon: ListChecks, desc: "เตรียมตัวก่อนหัตถการ" },
];

function AdminPage() {
  const [config, setConfig] = useState<PromptConfig>(EMPTY_CONFIG);
  const [promptIds, setPromptIds] = useState<LoadedPrompts["promptIds"] | null>(null);
  const [active, setActive] = useState<Section>("system");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const loadFromDynamo = useCallback(async () => {
    setLoading(true);
    try {
      const result = await loadPromptsFromDynamo();
      setConfig(result.config);
      setPromptIds(result.promptIds);
    } catch (e) {
      toast.error("โหลดข้อมูลไม่สำเร็จ", { description: (e as Error).message });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadFromDynamo();
  }, [loadFromDynamo]);

  const update = useCallback((patch: Partial<PromptConfig>) => {
    setConfig((prev) => ({ ...prev, ...patch }));
  }, []);

  const onSave = async () => {
    if (!promptIds) return;
    setSaving(true);
    try {
      const result = await savePromptsToDynamo({ data: { config, promptIds } });
      if (result.ok) {
        toast.success("บันทึกลง DynamoDB แล้ว ✓");
      } else {
        const label = (key: PromptKey) => PROMPT_TITLES[key];
        const lines = [
          result.saved.length ? `Saved: ${result.saved.map(label).join(", ")}` : "",
          result.skipped.length
            ? `Not saved — prompt item missing in DynamoDB (run the seed script): ${result.skipped.map(label).join(", ")}`
            : "",
          result.failed.length
            ? `Failed: ${result.failed
                .map(
                  (f) =>
                    `${label(f.section)} (${f.reason === "not_found" ? "item not found" : "error"})`,
                )
                .join(", ")}`
            : "",
        ].filter(Boolean);
        toast.warning("บันทึกได้ไม่ครบทุกส่วน", {
          description: lines.join("\n"),
          duration: 10_000,
        });
      }
    } catch (e) {
      toast.error("บันทึกไม่สำเร็จ", { description: (e as Error).message });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="min-h-screen bg-background">
      {/* Header */}
      <header className="border-b border-border/60 bg-card/50 backdrop-blur sticky top-0 z-30">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 py-4 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-xl bg-gradient-to-br from-primary to-accent flex items-center justify-center text-primary-foreground shadow-sm">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base sm:text-lg font-semibold leading-tight">
                {SITE.clinicName} · Prompt Admin
              </h1>
              <p className="text-xs text-muted-foreground">
                Edit the prompts used by {SITE.assistantName} · stored in DynamoDB
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="outline" onClick={loadFromDynamo} disabled={loading}>
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
              <span className="hidden sm:inline ml-2">รีโหลด</span>
            </Button>
            <Button size="sm" onClick={onSave} disabled={saving || loading || !promptIds}>
              <CloudUpload className="h-4 w-4 sm:mr-2" />
              <span className="hidden sm:inline">
                {saving ? "กำลังบันทึก..." : "บันทึกลง DynamoDB"}
              </span>
            </Button>
          </div>
        </div>
      </header>

      <div className="mx-auto max-w-7xl px-4 sm:px-6 py-6 grid gap-6 lg:grid-cols-[260px_1fr]">
        {/* Sidebar */}
        <nav className="lg:sticky lg:top-24 lg:self-start">
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-1 gap-2">
            {SECTIONS.map((s) => {
              const Icon = s.icon;
              const isActive = active === s.id;
              return (
                <button
                  key={s.id}
                  onClick={() => setActive(s.id)}
                  className={`group flex items-center gap-3 rounded-lg border px-3 py-2.5 text-left transition ${
                    isActive
                      ? "bg-primary text-primary-foreground border-primary shadow-sm"
                      : "bg-card hover:bg-muted/60 border-border/60"
                  }`}
                >
                  <Icon className={`h-4 w-4 shrink-0 ${isActive ? "" : "text-muted-foreground"}`} />
                  <div className="min-w-0">
                    <div className="text-sm font-medium truncate">{s.label}</div>
                    <div
                      className={`text-xs truncate ${
                        isActive ? "text-primary-foreground/70" : "text-muted-foreground"
                      }`}
                    >
                      {s.desc}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        </nav>

        {/* Main editor */}
        <main className="min-w-0 space-y-4">
          <Card className="p-4 sm:p-6">
            {loading ? (
              <LoadingSkeleton />
            ) : (
              <>
                {active === "system" && (
                  <SectionPanel
                    title="System Prompt"
                    desc={`บุคลิก กฎ และ flow การทำงานของ ${SITE.assistantName}`}
                  >
                    <Textarea
                      rows={22}
                      className="font-mono text-sm"
                      value={config.baseSystem}
                      onChange={(e) => update({ baseSystem: e.target.value })}
                    />
                  </SectionPanel>
                )}

                {active === "clinic" && (
                  <SectionPanel title="Clinic Info" desc="ข้อมูลคลินิกที่บอตจะใช้อ้างอิง">
                    <Textarea
                      rows={14}
                      className="font-mono text-sm"
                      value={config.clinicInfo}
                      onChange={(e) => update({ clinicInfo: e.target.value })}
                    />
                  </SectionPanel>
                )}

                {active === "products" && (
                  <SectionPanel
                    title="Products / บริการ"
                    desc="แก้ไข เพิ่ม หรือลบรายการบริการและราคา"
                  >
                    <ProductsEditor
                      products={config.products}
                      onChange={(products) => update({ products })}
                    />
                  </SectionPanel>
                )}

                {active === "promos" && (
                  <SectionPanel title="Promotions" desc="แคมเปญและโปรโมชันที่กำลังใช้งาน">
                    <PromotionsEditor
                      promotions={config.promotions}
                      onChange={(promotions) => update({ promotions })}
                    />
                  </SectionPanel>
                )}

                {active === "prep" && (
                  <SectionPanel title="Prep Tips" desc="คำแนะนำการเตรียมตัวก่อนหัตถการ">
                    <PrepTipsEditor
                      tips={config.prepTips}
                      onChange={(prepTips) => update({ prepTips })}
                    />
                  </SectionPanel>
                )}
              </>
            )}
          </Card>
        </main>
      </div>
    </div>
  );
}

function SectionPanel({
  title,
  desc,
  children,
}: {
  title: string;
  desc: string;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-semibold">{title}</h2>
        <p className="text-sm text-muted-foreground">{desc}</p>
      </div>
      {children}
    </div>
  );
}

function LoadingSkeleton() {
  return (
    <div className="space-y-4">
      <Skeleton className="h-6 w-40" />
      <Skeleton className="h-4 w-64" />
      <Skeleton className="h-64 w-full" />
    </div>
  );
}
