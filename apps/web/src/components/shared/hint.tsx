"use client";

import type { ReactElement, ReactNode } from "react";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

/**
 * Wraps a (possibly disabled) control with an explanatory tooltip.
 * Disabled buttons do not emit pointer events, so the trigger is a focusable span wrapper.
 */
export function Hint({ content, children }: { content?: ReactNode; children: ReactElement }) {
  if (!content) return children;
  return (
    <Tooltip>
      <TooltipTrigger render={<span tabIndex={0} className="inline-flex" />}>{children}</TooltipTrigger>
      <TooltipContent>{content}</TooltipContent>
    </Tooltip>
  );
}
