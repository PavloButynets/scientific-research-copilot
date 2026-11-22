"use client";

import { Fragment, type ReactNode } from "react";
import { cn } from "@/lib/utils";

const MARKER = /\[(\d+(?:\s*,\s*\d+)*)\]/g;
const INLINE = /(\*\*[^*\n]+\*\*|`[^`\n]+`)/g;

function renderInline(text: string, key: string): ReactNode[] {
  return text.split(INLINE).map((part, i) => {
    const k = `${key}-${i}`;
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) return <strong key={k}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2)
      return (
        <code key={k} className="rounded bg-muted px-1 py-0.5 font-mono text-[0.85em]">
          {part.slice(1, -1)}
        </code>
      );
    return <Fragment key={k}>{part}</Fragment>;
  });
}

function renderWithMarkers(
  text: string,
  key: string,
  known: Set<number>,
  active: number | null,
  onMarker: (n: number) => void,
): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let m: RegExpExecArray | null;
  let idx = 0;
  MARKER.lastIndex = 0;
  while ((m = MARKER.exec(text)) !== null) {
    if (m.index > last) out.push(...renderInline(text.slice(last, m.index), `${key}-t${idx}`));
    const nums = m[1].split(",").map((x) => Number(x.trim()));
    out.push(
      <span key={`${key}-m${idx}`} className="inline-flex gap-0.5 align-baseline">
        {nums.map((n) =>
          known.has(n) ? (
            <button
              key={n}
              type="button"
              onClick={() => onMarker(n)}
              className={cn(
                "rounded-md border px-1.5 text-[0.75em] leading-5 font-semibold tabular-nums transition-colors",
                active === n ? "border-primary bg-primary text-primary-foreground" : "border-primary/30 bg-primary/10 text-primary hover:bg-primary/20",
              )}
              aria-label={`Show citation ${n}`}
            >
              {n}
            </button>
          ) : (
            <span key={n} className="rounded-md border border-dashed px-1.5 text-[0.75em] leading-5 text-muted-foreground" title="No matching citation">
              {n}
            </span>
          ),
        )}
      </span>,
    );
    last = m.index + m[0].length;
    idx++;
  }
  if (last < text.length) out.push(...renderInline(text.slice(last), `${key}-t${idx}`));
  return out;
}

/** Minimal, safe markdown-ish renderer (paragraphs, bullets, headings, bold/code — no single-asterisk italics, since raw PDF text often contains stray asterisks) with clickable [n] citation chips. */
export function AnswerText({
  content,
  markers,
  active,
  onMarker,
}: {
  content: string;
  markers: number[];
  active: number | null;
  onMarker: (n: number) => void;
}) {
  const known = new Set(markers);
  const blocks = content.split(/\n{2,}/);
  return (
    <div className="space-y-3 text-sm leading-relaxed">
      {blocks.map((block, bi) => {
        const lines = block.split("\n");
        if (lines.every((l) => /^\s*[-*]\s+/.test(l)))
          return (
            <ul key={bi} className="list-disc space-y-1 pl-5">
              {lines.map((l, li) => (
                <li key={li}>{renderWithMarkers(l.replace(/^\s*[-*]\s+/, ""), `${bi}-${li}`, known, active, onMarker)}</li>
              ))}
            </ul>
          );
        if (lines.every((l) => /^\s*\d+\.\s+/.test(l)))
          return (
            <ol key={bi} className="list-decimal space-y-1 pl-5">
              {lines.map((l, li) => (
                <li key={li}>{renderWithMarkers(l.replace(/^\s*\d+\.\s+/, ""), `${bi}-${li}`, known, active, onMarker)}</li>
              ))}
            </ol>
          );
        const h = /^(#{1,4})\s+(.*)$/.exec(block);
        if (h && lines.length === 1)
          return (
            <p key={bi} className="font-semibold">
              {renderWithMarkers(h[2], `${bi}`, known, active, onMarker)}
            </p>
          );
        return (
          <p key={bi} className="whitespace-pre-line">
            {renderWithMarkers(block, `${bi}`, known, active, onMarker)}
          </p>
        );
      })}
    </div>
  );
}
