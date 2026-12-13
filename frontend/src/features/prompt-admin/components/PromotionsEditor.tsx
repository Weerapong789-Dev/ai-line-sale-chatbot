import { useState } from "react";
import { Plus, Trash2, ChevronDown, ChevronRight, Tag } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Card } from "@/components/ui/card";
import type { Promotion } from "@/features/prompt-admin/types";

type Props = {
  promotions: Promotion[];
  onChange: (next: Promotion[]) => void;
};

export function PromotionsEditor({ promotions, onChange }: Props) {
  const [openIdx, setOpenIdx] = useState<number | null>(0);

  const update = (i: number, patch: Partial<Promotion>) => {
    onChange(promotions.map((p, idx) => (idx === i ? { ...p, ...patch } : p)));
  };
  const remove = (i: number) => onChange(promotions.filter((_, idx) => idx !== i));
  const add = () => {
    onChange([
      ...promotions,
      {
        title: "🎉 โปรโมชันใหม่",
        category: "skin_quality",
        detail: "",
        original: "-",
        sale: "",
        saving: "",
        valid: "โปรโมชันปัจจุบัน",
      },
    ]);
    setOpenIdx(promotions.length);
  };

  return (
    <div className="space-y-3">
      {promotions.map((p, i) => {
        const open = openIdx === i;
        return (
          <Card key={i} className="overflow-hidden border-border/60">
            <button
              type="button"
              onClick={() => setOpenIdx(open ? null : i)}
              className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-muted/40 transition"
            >
              <div className="flex items-center gap-2 min-w-0">
                {open ? (
                  <ChevronDown className="h-4 w-4 shrink-0" />
                ) : (
                  <ChevronRight className="h-4 w-4 shrink-0" />
                )}
                <span className="font-medium truncate">{p.title}</span>
                <span className="inline-flex items-center gap-1 rounded-full bg-primary/10 text-primary px-2 py-0.5 text-xs">
                  <Tag className="h-3 w-3" /> {p.category}
                </span>
              </div>
              <Trash2
                className="h-4 w-4 text-muted-foreground hover:text-destructive shrink-0"
                onClick={(e) => {
                  e.stopPropagation();
                  if (confirm(`ลบ "${p.title}"?`)) remove(i);
                }}
              />
            </button>
            {open && (
              <div className="space-y-3 border-t border-border/60 p-4 bg-muted/20">
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <Label>ชื่อโปรโมชัน</Label>
                    <Input value={p.title} onChange={(e) => update(i, { title: e.target.value })} />
                  </div>
                  <div>
                    <Label>หมวดหมู่</Label>
                    <Input
                      value={p.category}
                      onChange={(e) => update(i, { category: e.target.value })}
                      placeholder="lifting, whitening, treatment..."
                    />
                  </div>
                </div>
                <div>
                  <Label>รายละเอียด</Label>
                  <Textarea
                    rows={2}
                    value={p.detail}
                    onChange={(e) => update(i, { detail: e.target.value })}
                  />
                </div>
                <div className="grid gap-3 sm:grid-cols-3">
                  <div>
                    <Label>ราคาปกติ</Label>
                    <Input
                      value={p.original}
                      onChange={(e) => update(i, { original: e.target.value })}
                    />
                  </div>
                  <div>
                    <Label>ราคาโปร</Label>
                    <Input value={p.sale} onChange={(e) => update(i, { sale: e.target.value })} />
                  </div>
                  <div>
                    <Label>ส่วนลด</Label>
                    <Input
                      value={p.saving}
                      onChange={(e) => update(i, { saving: e.target.value })}
                    />
                  </div>
                </div>
                <div>
                  <Label>ระยะเวลา / เงื่อนไข</Label>
                  <Input value={p.valid} onChange={(e) => update(i, { valid: e.target.value })} />
                </div>
              </div>
            )}
          </Card>
        );
      })}
      <Button onClick={add} variant="outline" className="w-full">
        <Plus className="h-4 w-4 mr-2" /> เพิ่มโปรโมชันใหม่
      </Button>
    </div>
  );
}
