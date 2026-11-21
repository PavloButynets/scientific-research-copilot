import { AlertCircle, Bot, CheckCircle2, FileText, Loader2, Quote } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { DocumentStatus, RunStatus } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const DOC_STYLE: Record<DocumentStatus, string> = {
  pending: "bg-muted text-muted-foreground",
  downloading: "bg-sky-500/15 text-sky-700 dark:text-sky-300",
  extracting: "bg-indigo-500/15 text-indigo-700 dark:text-indigo-300",
  embedding: "bg-violet-500/15 text-violet-700 dark:text-violet-300",
  ready: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  failed: "bg-destructive/15 text-destructive",
};

export function DocumentStatusBadge({ status }: { status: DocumentStatus }) {
  const busy = status !== "ready" && status !== "failed";
  return (
    <Badge variant="secondary" className={cn("gap-1 capitalize", DOC_STYLE[status])}>
      {busy && <Loader2 className="size-3 animate-spin" />}
      {status === "ready" && <CheckCircle2 className="size-3" />}
      {status === "failed" && <AlertCircle className="size-3" />}
      {status}
    </Badge>
  );
}

const RUN_STYLE: Record<RunStatus, string> = {
  queued: "bg-muted text-muted-foreground",
  running: "bg-sky-500/15 text-sky-700 dark:text-sky-300",
  completed: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  failed: "bg-destructive/15 text-destructive",
};

export function RunStatusBadge({ status }: { status: RunStatus }) {
  return (
    <Badge variant="secondary" className={cn("gap-1 capitalize", RUN_STYLE[status])}>
      {(status === "queued" || status === "running") && <Loader2 className="size-3 animate-spin" />}
      {status}
    </Badge>
  );
}

export function AnswerModeBadge({ mode }: { mode: string | null | undefined }) {
  if (mode === "generated")
    return (
      <Badge className="gap-1 bg-violet-600 text-white hover:bg-violet-600">
        <Bot className="size-3" /> AI-generated
      </Badge>
    );
  if (mode === "extractive")
    return (
      <Badge variant="secondary" className="gap-1 bg-amber-500/15 text-amber-800 dark:text-amber-300">
        <Quote className="size-3" /> Extractive — not AI-generated
      </Badge>
    );
  if (mode === "insufficient_evidence")
    return (
      <Badge variant="secondary" className="gap-1 bg-destructive/15 text-destructive">
        <AlertCircle className="size-3" /> Insufficient evidence
      </Badge>
    );
  return (
    <Badge variant="outline" className="gap-1">
      <FileText className="size-3" /> {mode ?? "unknown"}
    </Badge>
  );
}

export function ExperimentalBadge({ className }: { className?: string }) {
  return (
    <Badge variant="outline" className={cn("border-amber-500/50 text-amber-700 dark:text-amber-300", className)}>
      experimental
    </Badge>
  );
}
