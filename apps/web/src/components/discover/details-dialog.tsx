"use client";

import { ExternalLink, FileDown } from "lucide-react";
import { ErrorState } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Skeleton } from "@/components/ui/skeleton";
import { useExternalPublication } from "@/lib/api/hooks";
import type { Provider, SearchResultItem } from "@/lib/api/types";
import { PublicationActions } from "./publication-actions";
import { PublicationMeta } from "./publication-meta";

export function DetailsDialog({
  target,
  provider,
  savedId,
  collectionId,
  onSaved,
  onClose,
}: {
  target: SearchResultItem | null;
  provider: Provider;
  savedId: string | null;
  collectionId: string;
  onSaved: (externalId: string, id: string) => void;
  onClose: () => void;
}) {
  const q = useExternalPublication(target ? provider : null, target?.external_id ?? null);
  const item = q.data ?? target;
  return (
    <Dialog open={!!target} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90svh] sm:max-w-2xl">
        {item && (
          <>
            <DialogHeader>
              <DialogTitle className="pr-6 leading-snug">{item.title}</DialogTitle>
              <DialogDescription>
                {provider === "openalex" ? "OpenAlex" : "Semantic Scholar"} · <span className="font-mono text-xs">{item.external_id}</span>
              </DialogDescription>
            </DialogHeader>
            <ScrollArea className="max-h-[60svh] pr-3">
              <div className="space-y-4">
                <PublicationMeta item={item} />
                {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} title="Could not load full record" />}
                <section className="space-y-1">
                  <h3 className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">Authors</h3>
                  {q.isPending ? (
                    <Skeleton className="h-4 w-2/3" />
                  ) : item.authors.length ? (
                    <div className="flex flex-wrap gap-1">
                      {item.authors.map((a, i) => (
                        <Badge key={`${a.display_name}-${i}`} variant="secondary" className="font-normal">
                          {a.orcid ? (
                            <a href={a.orcid.startsWith("http") ? a.orcid : `https://orcid.org/${a.orcid}`} target="_blank" rel="noreferrer" className="hover:underline">
                              {a.display_name}
                            </a>
                          ) : (
                            a.display_name
                          )}
                        </Badge>
                      ))}
                    </div>
                  ) : (
                    <p className="text-sm text-muted-foreground">Unknown authors</p>
                  )}
                </section>
                <section className="space-y-1">
                  <h3 className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">Abstract</h3>
                  {q.isPending && !item.abstract ? (
                    <div className="space-y-2">
                      <Skeleton className="h-3" />
                      <Skeleton className="h-3" />
                      <Skeleton className="h-3 w-1/2" />
                    </div>
                  ) : item.abstract ? (
                    <p className="text-sm leading-relaxed whitespace-pre-line">{item.abstract}</p>
                  ) : (
                    <p className="text-sm text-muted-foreground italic">No abstract available</p>
                  )}
                </section>
                {item.concepts.length > 0 && (
                  <section className="space-y-1">
                    <h3 className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">Concepts</h3>
                    <div className="flex flex-wrap gap-1">
                      {item.concepts.map((c) => (
                        <Badge key={c} variant="outline" className="font-normal">
                          {c}
                        </Badge>
                      ))}
                    </div>
                  </section>
                )}
              </div>
            </ScrollArea>
            <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-3">
              <div className="flex gap-2">
                {item.landing_page_url && (
                  <Button variant="ghost" size="sm" nativeButton={false} render={<a href={item.landing_page_url} target="_blank" rel="noreferrer" />}>
                    <ExternalLink /> Landing page
                  </Button>
                )}
                {item.open_access_pdf_url && (
                  <Button variant="ghost" size="sm" nativeButton={false} render={<a href={item.open_access_pdf_url} target="_blank" rel="noreferrer" />}>
                    <FileDown /> PDF
                  </Button>
                )}
              </div>
              <PublicationActions item={item} provider={provider} savedId={savedId} collectionId={collectionId} onSaved={onSaved} />
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
