import type { CSSProperties } from "react";

export const axisTick = { fill: "var(--muted-foreground)", fontSize: 11 };
export const gridStroke = "var(--border)";
export const tooltipStyle: CSSProperties = {
  background: "var(--popover)",
  color: "var(--popover-foreground)",
  border: "1px solid var(--border)",
  borderRadius: 8,
  fontSize: 12,
};
export const tooltipLabelStyle: CSSProperties = { color: "var(--popover-foreground)", fontWeight: 600 };
export const tooltipItemStyle: CSSProperties = { color: "var(--popover-foreground)" };
