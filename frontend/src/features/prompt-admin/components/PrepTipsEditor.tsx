import { useState } from "react";
import { Plus, Trash2, ChevronDown, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Card } from "@/components/ui/card";
import type { PrepTip } from "@/features/prompt-admin/types";

type Props = {
  tips: PrepTip[];
  onChange: (next: PrepTip[]) => void;
};

export function PrepTipsEditor({ tips, onChange }: Props) {
  const [openIdx, setOpenIdx] = useState<number | null>(0);
  const update = (i: number, patch: Partial<PrepTip>) =>
    onChange(tips.map((t, idx) => (idx === i ? { ...t, ...patch } : t)));
  const remove = (i: number) => onChange(tips.filter((_, idx) => idx !== i));
  const add = () => {
    onChange([...tips, { key: `tip-${Date.now()}`, title: "การเตรียมตัว", body: "" }]);
    setOpenIdx(tips.length);
  };

  return (
    <div className="space-y-3">
      {tips.map((t, i) => {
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
                <span className="font-medium truncate">{t.title}</span>
              </div>
              <Trash2
                className="h-4 w-4 text-muted-foreground hover:text-destructive shrink-0"
                onClick={(e) => {
                  e.stopPropagation();
                  if (confirm(`ลบ "${t.title}"?`)) remove(i);
                }}
              />
            </button>
            {open && (
              <div className="space-y-3 border-t border-border/60 p-4 bg-muted/20">
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <Label>Key</Label>
                    <Input value={t.key} onChange={(e) => update(i, { key: e.target.value })} />
                  </div>
                  <div>
                    <Label>หัวข้อ</Label>
                    <Input value={t.title} onChange={(e) => update(i, { title: e.target.value })} />
                  </div>
                </div>
                <div>
                  <Label>เนื้อหา</Label>
                  <Textarea
                    rows={5}
                    value={t.body}
                    onChange={(e) => update(i, { body: e.target.value })}
                  />
                </div>
              </div>
            )}
          </Card>
        );
      })}
      <Button onClick={add} variant="outline" className="w-full">
        <Plus className="h-4 w-4 mr-2" /> เพิ่มหัวข้อเตรียมตัว
      </Button>
    </div>
  );
}
