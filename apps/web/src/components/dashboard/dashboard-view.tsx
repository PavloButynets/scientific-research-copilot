"use client";

import {
  BookOpen,
  Bot,
  CheckCircle2,
  Database,
  FileText,
  FlaskConical,
  FolderOpen,
  Layers,
  Loader2,
  MessageSquareText,
  Quote,
  Search,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { PageHeader } from "@/components/layout/page-header";
import { EmptyState, ErrorState } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useCollections, usePublications, useSessions, useSystemInfo, useSystemReady, useSystemStats } from "@/lib/api/hooks";
import { formatAuthors, formatNumber, formatRelative, strategyName } from "@/lib/utils/format";
import { cn } from "@/lib/utils";

function StatCard({ label, value, icon: Icon, hint }: { label: string; value: ReactNode; icon: LucideIcon; hint?: ReactNode }) {
  return (
    <Card size="sm">
      <CardContent className="flex items-start justify-between gap-2">
        <div className="space-y-1">
          <p className="text-xs font-medium text-muted-foreground">{label}</p>
          <p className="text-2xl font-semibold tabular-nums">{value}</p>
          {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
        </div>
        <div className="rounded-lg bg-primary/10 p-2 text-primary">
          <Icon className="size-4" />
        </div>
      </CardContent>
    </Card>
  );
}

function StatsGrid() {
  const { data, isPending, isError, error, refetch } = useSystemStats();
  if (isError) return <ErrorState error={error} onRetry={() => void refetch()} title="Could not load statistics" />;
  if (isPending)
    return (
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {Array.from({ length: 6 }, (_, i) => (
          <Skeleton key={i} className="h-24 rounded-xl" />
        ))}
      </div>
    );
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
      <StatCard label="Publications" value={formatNumber(data.publications)} icon={BookOpen} />
      <StatCard label="Collections" value={formatNumber(data.collections)} icon={FolderOpen} />
      <StatCard
        label="Documents"
        value={formatNumber(data.documents)}
        icon={FileText}
        hint={
          <>
            {data.documents_ready} ready
            {data.documents_processing > 0 && ` · ${data.documents_processing} processing`}
            {data.documents_failed > 0 && <span className="text-destructive"> · {data.documents_failed} failed</span>}
          </>
        }
      />
      <StatCard label="Chunks indexed" value={formatNumber(data.chunks)} icon={Layers} />
      <StatCard label="Answers" value={formatNumber(data.answers)} icon={MessageSquareText} />
      <StatCard label="Experiments" value={formatNumber(data.experiments)} icon={FlaskConical} />
    </div>
  );
}

function StatusRow({ label, value, ok }: { label: string; value: ReactNode; ok: boolean | null }) {
  return (
    <div className="flex items-center justify-between gap-3 py-2 text-sm">
      <span className="text-muted-foreground">{label}</span>
      <span className="flex items-center gap-1.5 text-right font-medium">
        {ok === true && <CheckCircle2 className="size-4 text-emerald-500" />}
        {ok === false && <XCircle className="size-4 text-destructive" />}
        {ok === null && <Loader2 className="size-4 animate-spin text-muted-foreground" />}
        {value}
      </span>
    </div>
  );
}

function SystemStatus() {
  const info = useSystemInfo();
  const ready = useSystemReady();
  const check = (v: string | undefined) => (v === undefined ? null : v.startsWith("ok"));
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Database className="size-4" /> System status
        </CardTitle>
        <CardDescription>Backend configuration and dependency health</CardDescription>
      </CardHeader>
      <CardContent>
        {info.isError ? (
          <ErrorState error={info.error} onRetry={() => void info.refetch()} title="API unreachable" />
        ) : info.isPending ? (
          <div className="space-y-2">
            {Array.from({ length: 5 }, (_, i) => (
              <Skeleton key={i} className="h-6" />
            ))}
          </div>
        ) : (
          <div className="divide-y">
            <div className="pb-3">
              {info.data.llm_configured ? (
                <div className="flex items-start gap-3 rounded-lg bg-violet-500/10 p-3">
                  <Bot className="mt-0.5 size-4 text-violet-600" />
                  <div className="text-sm">
                    <p className="font-medium">LLM configured</p>
                    <p className="text-muted-foreground">
                      {info.data.llm_provider} · {info.data.llm_model ?? "default model"} — answers can be AI-generated.
                    </p>
                  </div>
                </div>
              ) : (
                <div className="flex items-start gap-3 rounded-lg bg-amber-500/10 p-3">
                  <Quote className="mt-0.5 size-4 text-amber-600" />
                  <div className="text-sm">
                    <p className="font-medium">Extractive mode</p>
                    <p className="text-muted-foreground">
                      No LLM provider configured. Answers are the most relevant retrieved passages, not AI-generated text.
                    </p>
                  </div>
                </div>
              )}
            </div>
            <StatusRow label="Embedding model" value={<span className="font-mono text-xs">{info.data.embedding_model}</span>} ok={true} />
            <StatusRow label="Embedding dim" value={info.data.embedding_dim} ok={true} />
            <StatusRow label="Reranker" value={info.data.reranker_enabled ? "enabled" : "disabled"} ok={info.data.reranker_enabled} />
            <StatusRow label="Default strategy" value={`${strategyName(info.data.default_strategy)} · ${info.data.default_budget} tokens`} ok={true} />
            {ready.isError ? (
              <StatusRow label="Readiness" value="unavailable" ok={false} />
            ) : (
              <>
                <StatusRow label="Database" value={ready.data?.database ?? "…"} ok={check(ready.data?.database)} />
                <StatusRow label="pgvector" value={ready.data?.pgvector ?? "…"} ok={check(ready.data?.pgvector)} />
                <StatusRow label="Redis" value={ready.data?.redis ?? "…"} ok={check(ready.data?.redis)} />
              </>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function RecentCard({ title, href, icon: Icon, children }: { title: string; href: string; icon: LucideIcon; children: ReactNode }) {
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <CardTitle className="flex items-center gap-2">
          <Icon className="size-4" /> {title}
        </CardTitle>
        <Button variant="ghost" size="sm" nativeButton={false} render={<Link href={href} />}>
          View all
        </Button>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function RowsSkeleton() {
  return (
    <div className="space-y-3">
      {Array.from({ length: 3 }, (_, i) => (
        <Skeleton key={i} className="h-10" />
      ))}
    </div>
  );
}

function RecentCollections() {
  const { data, isPending, isError, error, refetch } = useCollections();
  const items = [...(data ?? [])].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, 5);
  return (
    <RecentCard title="Recent collections" href="/library?tab=collections" icon={FolderOpen}>
      {isError ? (
        <ErrorState error={error} onRetry={() => void refetch()} />
      ) : isPending ? (
        <RowsSkeleton />
      ) : items.length === 0 ? (
        <EmptyState icon={FolderOpen} title="No collections yet" description="Group publications into research collections in the Library." />
      ) : (
        <ul className="divide-y">
          {items.map((c) => (
            <li key={c.id} className="flex items-center justify-between gap-2 py-2.5">
              <div className="min-w-0">
                <p className="truncate text-sm font-medium">{c.name}</p>
                <p className="text-xs text-muted-foreground">updated {formatRelative(c.updated_at)}</p>
              </div>
              <div className="flex shrink-0 gap-1">
                <Badge variant="secondary">{c.publication_count} pubs</Badge>
                <Badge variant="outline">{c.ready_document_count} docs</Badge>
              </div>
            </li>
          ))}
        </ul>
      )}
    </RecentCard>
  );
}

function RecentPublications() {
  const { data, isPending, isError, error, refetch } = usePublications({ page: 1, per_page: 5 });
  return (
    <RecentCard title="Recently saved publications" href="/library" icon={BookOpen}>
      {isError ? (
        <ErrorState error={error} onRetry={() => void refetch()} />
      ) : isPending ? (
        <RowsSkeleton />
      ) : data.items.length === 0 ? (
        <EmptyState
          icon={Search}
          title="Library is empty"
          description="Find papers in Discover and save them here."
          action={
            <Button size="sm" variant="outline" nativeButton={false} render={<Link href="/discover" />}>
              Discover publications
            </Button>
          }
        />
      ) : (
        <ul className="divide-y">
          {data.items.map((p) => (
            <li key={p.id} className="py-2.5">
              <p className="line-clamp-1 text-sm font-medium">{p.title}</p>
              <p className="line-clamp-1 text-xs text-muted-foreground">
                {formatAuthors(p.authors, 2)}
                {p.publication_year ? ` · ${p.publication_year}` : ""}
                {p.ready_document_count > 0 ? " · PDF ready" : ""}
              </p>
            </li>
          ))}
        </ul>
      )}
    </RecentCard>
  );
}

function RecentSessions() {
  const { data, isPending, isError, error, refetch } = useSessions();
  const items = [...(data ?? [])].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, 5);
  return (
    <RecentCard title="Recent analysis sessions" href="/analyze" icon={MessageSquareText}>
      {isError ? (
        <ErrorState error={error} onRetry={() => void refetch()} />
      ) : isPending ? (
        <RowsSkeleton />
      ) : items.length === 0 ? (
        <EmptyState icon={MessageSquareText} title="No sessions yet" description="Ask evidence-grounded questions in Analyze." />
      ) : (
        <ul className="divide-y">
          {items.map((s) => (
            <li key={s.id}>
              <Link href={`/analyze?session=${s.id}`} className={cn("flex items-center justify-between gap-2 py-2.5 hover:text-primary")}>
                <span className="min-w-0 truncate text-sm font-medium">{s.title}</span>
                <span className="shrink-0 text-xs text-muted-foreground">
                  {s.message_count} msgs · {formatRelative(s.updated_at)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </RecentCard>
  );
}

export function DashboardView() {
  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Your research workspace at a glance."
        actions={
          <>
            <Button variant="outline" nativeButton={false} render={<Link href="/discover" />}>
              <Search /> Discover
            </Button>
            <Button nativeButton={false} render={<Link href="/analyze" />}>
              <MessageSquareText /> Ask a question
            </Button>
          </>
        }
      />
      <div className="space-y-6">
        <StatsGrid />
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="lg:col-span-1">
            <SystemStatus />
          </div>
          <div className="grid gap-6 lg:col-span-2 md:grid-cols-2">
            <RecentCollections />
            <RecentSessions />
            <div className="md:col-span-2">
              <RecentPublications />
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
