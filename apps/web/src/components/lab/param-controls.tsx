"use client";

import { Label } from "@/components/ui/label";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import type { ParamSpec } from "@/lib/api/types";
import { humanize } from "@/lib/utils/format";

export type ParamValue = number | boolean | string;
export type ParamValues = Record<string, ParamValue>;

export function defaultParams(specs: ParamSpec[]): ParamValues {
  const out: ParamValues = {};
  for (const s of specs) {
    if (s.default !== undefined && s.default !== null) out[s.name] = s.default as ParamValue;
  }
  return out;
}

function decimals(step: number) {
  const s = String(step);
  return s.includes(".") ? s.split(".")[1].length : 0;
}

/** Renders controls for a strategy's `params` (ParamSpec list) — int/float sliders, bool switches. */
export function ParamControls({
  specs,
  values,
  onChange,
  idPrefix,
}: {
  specs: ParamSpec[];
  values: ParamValues;
  onChange: (name: string, value: ParamValue) => void;
  idPrefix: string;
}) {
  if (specs.length === 0) return <p className="text-xs text-muted-foreground">No tunable parameters.</p>;
  return (
    <div className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
      {specs.map((s) => {
        const id = `${idPrefix}-${s.name}`;
        const value = values[s.name] ?? (s.default as ParamValue | null) ?? null;
        if (s.type === "bool" || s.type === "boolean")
          return (
            <div key={s.name} className="flex items-start justify-between gap-3">
              <div>
                <Label htmlFor={id} className="text-xs">
                  {humanize(s.name)}
                </Label>
                {s.description && <p className="text-[11px] text-muted-foreground">{s.description}</p>}
              </div>
              <Switch id={id} checked={value === true} onCheckedChange={(c) => onChange(s.name, c)} />
            </div>
          );
        if (s.type === "int" || s.type === "float" || s.type === "number") {
          const isInt = s.type === "int";
          const min = s.min ?? 0;
          const max = s.max ?? (isInt ? 100 : 1);
          const step = s.step ?? (isInt ? 1 : (max - min) / 100);
          const num = typeof value === "number" ? value : min;
          return (
            <div key={s.name} className="space-y-1.5">
              <div className="flex items-center justify-between text-xs">
                <Label htmlFor={id} className="text-xs">
                  {humanize(s.name)}
                </Label>
                <span className="font-mono tabular-nums">{isInt ? num : num.toFixed(decimals(step))}</span>
              </div>
              <Slider
                id={id}
                min={min}
                max={max}
                step={step}
                value={[num]}
                onValueChange={(v) => {
                  const n = Array.isArray(v) ? v[0] : (v as number);
                  onChange(s.name, isInt ? Math.round(n) : Number(n.toFixed(6)));
                }}
                aria-label={humanize(s.name)}
              />
              {s.description && <p className="text-[11px] text-muted-foreground">{s.description}</p>}
            </div>
          );
        }
        return (
          <p key={s.name} className="text-xs text-muted-foreground">
            {humanize(s.name)}: unsupported parameter type “{s.type}” (default {String(s.default)} is used)
          </p>
        );
      })}
    </div>
  );
}
