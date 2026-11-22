"use client";

import { ExperimentalBadge } from "@/components/shared/status-badges";
import { Checkbox } from "@/components/ui/checkbox";
import type { Strategy } from "@/lib/api/types";
import { isExperimental, strategyColor } from "@/lib/utils/viz";
import { cn } from "@/lib/utils";

export function StrategyPicker({
  strategies,
  value,
  onChange,
  idPrefix,
  columns = 2,
}: {
  strategies: Strategy[];
  value: string[];
  onChange: (v: string[]) => void;
  idPrefix: string;
  columns?: 1 | 2;
}) {
  const toggle = (name: string, on: boolean) =>
    onChange(on ? strategies.map((s) => s.name).filter((n) => n === name || value.includes(n)) : value.filter((n) => n !== name));
  return (
    <div className={cn("grid gap-2", columns === 2 && "sm:grid-cols-2")}>
      {strategies.map((s) => {
        const checked = value.includes(s.name);
        const id = `${idPrefix}-${s.name}`;
        return (
          <label
            key={s.name}
            htmlFor={id}
            className={cn("flex cursor-pointer items-start gap-2.5 rounded-lg border p-2.5 transition-colors", checked ? "border-primary/50 bg-primary/5" : "hover:bg-muted/50")}
          >
            <Checkbox id={id} checked={checked} onCheckedChange={(c) => toggle(s.name, c)} className="mt-0.5" />
            <span className="space-y-0.5">
              <span className="flex items-center gap-1.5 text-sm font-medium">
                <span className="size-2.5 rounded-sm" style={{ background: strategyColor(s.name) }} />
                {s.label.replace(" (experimental)", "")}
                {isExperimental(s.name) && <ExperimentalBadge className="h-4 px-1 text-[10px]" />}
              </span>
              <span className="block text-[11px] leading-snug text-muted-foreground">{s.description}</span>
            </span>
          </label>
        );
      })}
    </div>
  );
}
