import { useState } from "react";
import { Plus, Trash2, ChevronDown, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Card } from "@/components/ui/card";
import type { Product } from "@/features/prompt-admin/types";

type Props = {
  products: Product[];
  onChange: (next: Product[]) => void;
};

export function ProductsEditor({ products, onChange }: Props) {
  const [openIdx, setOpenIdx] = useState<number | null>(0);

  const update = (i: number, patch: Partial<Product>) => {
    onChange(products.map((p, idx) => (idx === i ? { ...p, ...patch } : p)));
  };
  const remove = (i: number) => {
    onChange(products.filter((_, idx) => idx !== i));
  };
  const add = () => {
    onChange([
      ...products,
      {
        key: `new-product-${Date.now()}`,
        name: "บริการใหม่",
        description: "",
        price: "",
        suitable_for: "",
        downtime: "",
        tips: "",
      },
    ]);
    setOpenIdx(products.length);
  };

  return (
    <div className="space-y-3">
      {products.map((p, i) => {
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
                <span className="font-medium truncate">{p.name || "(ไม่มีชื่อ)"}</span>
                <span className="text-xs text-muted-foreground truncate">{p.key}</span>
              </div>
              <Trash2
                className="h-4 w-4 text-muted-foreground hover:text-destructive shrink-0"
                onClick={(e) => {
                  e.stopPropagation();
                  if (confirm(`ลบ "${p.name}"?`)) remove(i);
                }}
              />
            </button>
            {open && (
              <div className="space-y-3 border-t border-border/60 p-4 bg-muted/20">
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <Label>Key (id)</Label>
                    <Input value={p.key} onChange={(e) => update(i, { key: e.target.value })} />
                  </div>
                  <div>
                    <Label>ชื่อบริการ</Label>
                    <Input value={p.name} onChange={(e) => update(i, { name: e.target.value })} />
                  </div>
                </div>
                <div>
                  <Label>คำอธิบาย</Label>
                  <Textarea
                    rows={2}
                    value={p.description}
                    onChange={(e) => update(i, { description: e.target.value })}
                  />
                </div>
                <div>
                  <Label>ราคา (รองรับหลายบรรทัด)</Label>
                  <Textarea
                    rows={4}
                    value={p.price}
                    onChange={(e) => update(i, { price: e.target.value })}
                  />
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <Label>เหมาะกับ</Label>
                    <Textarea
                      rows={2}
                      value={p.suitable_for}
                      onChange={(e) => update(i, { suitable_for: e.target.value })}
                    />
                  </div>
                  <div>
                    <Label>Downtime</Label>
                    <Input
                      value={p.downtime}
                      onChange={(e) => update(i, { downtime: e.target.value })}
                    />
                  </div>
                </div>
                <div>
                  <Label>Tips</Label>
                  <Textarea
                    rows={2}
                    value={p.tips}
                    onChange={(e) => update(i, { tips: e.target.value })}
                  />
                </div>
              </div>
            )}
          </Card>
        );
      })}
      <Button onClick={add} variant="outline" className="w-full">
        <Plus className="h-4 w-4 mr-2" /> เพิ่มบริการใหม่
      </Button>
    </div>
  );
}
