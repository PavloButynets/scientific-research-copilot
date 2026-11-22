"use client";

import { AlertTriangle, MessageSquarePlus, MessageSquareText, Quote, Trash2, User } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { PageHeader } from "@/components/layout/page-header";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { SimpleSelect } from "@/components/shared/simple-select";
import { EmptyState, ErrorState } from "@/components/shared/states";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/lib/api/client";
import {
  useAsk,
  useCollections,
  useCreateSession,
  useDeleteSession,
  useSession,
  useSessions,
  useStrategies,
  useSystemInfo,
} from "@/lib/api/hooks";
import type { Session } from "@/lib/api/types";
import { formatRelative } from "@/lib/utils/format";
import { cn } from "@/lib/utils";
import { AnswerMessage } from "./answer-message";
import { AskComposer, type AskValues } from "./ask-composer";

const ALL = "__all";

function SessionList({
  sessions,
  activeId,
  onSelect,
  onDelete,
}: {
  sessions: Session[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onDelete: (s: Session) => void;
}) {
  return (
    <ul className="space-y-1">
      {sessions.map((s) => (
        <li key={s.id} className="group relative">
          <button
            type="button"
            onClick={() => onSelect(s.id)}
            className={cn(
              "w-full rounded-lg px-3 py-2 pr-9 text-left transition-colors",
              s.id === activeId ? "bg-primary/10 text-primary" : "hover:bg-muted",
            )}
          >
            <p className="line-clamp-1 text-sm font-medium">{s.title}</p>
            <p className="text-xs text-muted-foreground">
              {Math.floor(s.message_count / 2)} Q&A · {formatRelative(s.updated_at)}
            </p>
          </button>
          <Button
            size="icon-xs"
            variant="ghost"
            aria-label="Delete session"
            className="absolute top-2 right-2 opacity-0 group-hover:opacity-100 focus-visible:opacity-100"
            onClick={() => onDelete(s)}
          >
            <Trash2 className="text-destructive" />
          </Button>
        </li>
      ))}
    </ul>
  );
}

export function AnalyzeView() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const sessionId = params.get("session");
  const [scope, setScope] = useState<string>(ALL);
  const [deleting, setDeleting] = useState<Session | null>(null);
  const [pendingQuestion, setPendingQuestion] = useState<string | null>(null);
  const [askError, setAskError] = useState<unknown>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  const info = useSystemInfo();
  const strategies = useStrategies();
  const collections = useCollections();
  const sessions = useSessions(scope === ALL ? null : scope);
  const session = useSession(sessionId);
  const createSession = useCreateSession();
  const deleteSession = useDeleteSession();
  const ask = useAsk();

  const selectSession = (id: string | null) => router.replace(id ? `${pathname}?session=${id}` : pathname, { scroll: false });

  const messageCount = session.data?.messages.length ?? 0;
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messageCount, pendingQuestion]);

  const activeCollection = session.data ? session.data.collection_id : scope === ALL ? null : scope;
  const collection = collections.data?.find((c) => c.id === activeCollection) ?? null;
  const noReadyDocs = collection !== null && collection.ready_document_count === 0;

  const onAsk = async (v: AskValues, reset: () => void) => {
    setAskError(null);
    setPendingQuestion(v.question);
    try {
      let id = sessionId;
      if (!id) {
        const s = await createSession.mutateAsync({
          title: v.question.length > 80 ? `${v.question.slice(0, 77)}…` : v.question,
          collection_id: scope === ALL ? null : scope,
        });
        id = s.id;
        selectSession(id);
      }
      await ask.mutateAsync({ sessionId: id, question: v.question, strategy: v.strategy, budget: v.budget, mode: v.mode, params: {} });
      reset();
    } catch (e) {
      setAskError(e);
      toast.error("Question failed", { description: errorMessage(e) });
    } finally {
      setPendingQuestion(null);
    }
  };

  const ready = info.data && strategies.data;
  const pending = ask.isPending || createSession.isPending;

  return (
    <>
      <PageHeader
        title="Analyze"
        description="Ask questions answered strictly from your ingested papers, with page-level citations."
      />
      <div className="grid gap-6 lg:grid-cols-[18rem_1fr]">
        <Card className="h-fit lg:sticky lg:top-6">
          <CardHeader className="grid-cols-[minmax(0,1fr)] space-y-3">
            <CardTitle className="text-sm">Scope & history</CardTitle>
            <SimpleSelect
              aria-label="Collection scope"
              value={scope}
              onChange={(v) => {
                setScope(v || ALL);
                selectSession(null);
              }}
              options={[
                { value: ALL, label: "All documents" },
                ...(collections.data ?? []).map((c) => ({ value: c.id, label: `${c.name} (${c.ready_document_count} docs)` })),
              ]}
            />
            <Button variant="outline" size="sm" onClick={() => selectSession(null)} disabled={!sessionId}>
              <MessageSquarePlus /> New session
            </Button>
          </CardHeader>
          <CardContent className="max-h-[55svh] overflow-y-auto">
            {sessions.isError ? (
              <ErrorState error={sessions.error} onRetry={() => void sessions.refetch()} />
            ) : sessions.isPending ? (
              <div className="space-y-2">
                <Skeleton className="h-12" />
                <Skeleton className="h-12" />
              </div>
            ) : sessions.data.length === 0 ? (
              <p className="py-4 text-center text-xs text-muted-foreground">No sessions in this scope yet. Ask a question to start one.</p>
            ) : (
              <SessionList sessions={sessions.data} activeId={sessionId} onSelect={selectSession} onDelete={setDeleting} />
            )}
          </CardContent>
        </Card>

        <div className="flex min-w-0 flex-col gap-4">
          {info.data && !info.data.llm_configured && (
            <Alert>
              <Quote />
              <AlertTitle>Extractive mode</AlertTitle>
              <AlertDescription>
                No LLM provider is configured, so answers are the most relevant retrieved passages — not AI-generated text.
              </AlertDescription>
            </Alert>
          )}
          {noReadyDocs && (
            <Alert variant="destructive">
              <AlertTriangle />
              <AlertTitle>No processed documents in “{collection.name}”</AlertTitle>
              <AlertDescription>
                Import or upload PDFs into this collection first (
                <Link href="/library?tab=documents" className="underline">
                  Library → Documents
                </Link>
                ).
              </AlertDescription>
            </Alert>
          )}

          <div className="space-y-4">
            {sessionId && session.isError ? (
              <ErrorState error={session.error} onRetry={() => void session.refetch()} title="Could not load session" />
            ) : sessionId && session.isPending ? (
              <div className="space-y-3">
                <Skeleton className="ml-auto h-10 w-1/2" />
                <Skeleton className="h-40" />
              </div>
            ) : !sessionId && !pendingQuestion ? (
              <EmptyState
                icon={MessageSquareText}
                title="Start a new analysis session"
                description="Pick a scope on the left, then ask a question. Every answer lists the exact passages it is grounded in."
              />
            ) : (
              <>
                {session.data?.messages.map((m) =>
                  m.role === "user" ? (
                    <div key={m.id} className="flex justify-end">
                      <div className="flex max-w-[85%] items-start gap-2 rounded-xl bg-primary px-4 py-2.5 text-sm text-primary-foreground">
                        <User className="mt-0.5 size-4 shrink-0 opacity-70" />
                        <p className="whitespace-pre-line">{m.content}</p>
                      </div>
                    </div>
                  ) : (
                    <AnswerMessage key={m.id} msg={m} />
                  ),
                )}
                {session.data && session.data.messages.length === 0 && !pendingQuestion && (
                  <EmptyState icon={MessageSquareText} title="No questions yet" description="Ask the first question in this session below." />
                )}
                {pendingQuestion && (
                  <>
                    <div className="flex justify-end">
                      <div className="max-w-[85%] rounded-xl bg-primary/80 px-4 py-2.5 text-sm text-primary-foreground">{pendingQuestion}</div>
                    </div>
                    <div className="space-y-2 rounded-xl border p-4">
                      <Skeleton className="h-4 w-32" />
                      <Skeleton className="h-3" />
                      <Skeleton className="h-3" />
                      <Skeleton className="h-3 w-2/3" />
                      <p className="pt-1 text-xs text-muted-foreground">Retrieving and selecting evidence…</p>
                    </div>
                  </>
                )}
              </>
            )}
            {askError !== null && !pending && <ErrorState error={askError} title="The last question failed" />}
            <div ref={bottomRef} />
          </div>

          {info.isError || strategies.isError ? (
            <ErrorState
              error={info.error ?? strategies.error}
              onRetry={() => {
                void info.refetch();
                void strategies.refetch();
              }}
              title="Cannot load strategies / system info"
            />
          ) : !ready ? (
            <Skeleton className="h-36 rounded-xl" />
          ) : (
            <div className="sticky bottom-4">
              <AskComposer
                strategies={strategies.data}
                defaultStrategy={info.data.default_strategy}
                defaultBudget={info.data.default_budget}
                llmConfigured={info.data.llm_configured}
                pending={pending}
                disabledReason={noReadyDocs ? "This collection has no processed documents yet" : undefined}
                onAsk={(v, reset) => void onAsk(v, reset)}
              />
            </div>
          )}
        </div>
      </div>
      <ConfirmDialog
        open={!!deleting}
        onOpenChange={(o) => !o && setDeleting(null)}
        title="Delete session?"
        description={`“${deleting?.title ?? ""}” and its answers will be deleted.`}
        pending={deleteSession.isPending}
        onConfirm={() =>
          deleting &&
          deleteSession.mutate(deleting.id, {
            onSuccess: () => {
              if (deleting.id === sessionId) selectSession(null);
              setDeleting(null);
              toast.success("Session deleted");
            },
            onError: (e) => toast.error("Delete failed", { description: errorMessage(e) }),
          })
        }
      />
    </>
  );
}
