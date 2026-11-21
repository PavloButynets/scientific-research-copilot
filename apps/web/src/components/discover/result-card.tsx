"use client";

import { ChevronDown, Info } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import type { Provider, SearchResultItem } from "@/lib/api/types";
import { formatAuthors } from "@/lib/utils/format";
import { cn } from "@/lib/utils";
import { PublicationActions } from "./publication-actions";
import { PublicationMeta } from "./publication-meta";

export function ResultCard({
  item,
  provider,
  savedId,
  collectionId,
  onSaved,
  onDetails,
}: {
  item: SearchResultItem;
  provider: Provider;
  savedId: string | null;
  collectionId: string;
  onSaved: (externalId: string, id: string) => void;
  onDetails: () => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Card>
      <CardContent className="space-y-3">
        <div className="space-y-1">
          <button type="button" onClick={onDetails} className="text-left text-base leading-snug font-semibold hover:text-primary">
            {item.title}
          </button>
          <p className="text-sm text-muted-foreground">{formatAuthors(item.authors)}</p>
          <PublicationMeta item={item} />
        </div>
        {item.abstract ? (
          <div>
            <p className={cn("text-sm leading-relaxed text-foreground/85", !open && "line-clamp-3")}>{item.abstract}</p>
            <button
              type="button"
              onClick={() => setOpen((o) => !o)}
              className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary"
              aria-expanded={open}
            >
              {open ? "Show less" : "Show full abstract"}
              <ChevronDown className={cn("size-3 transition-transform", open && "rotate-180")} />
            </button>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground italic">No abstract available</p>
        )}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-3">
          <Button size="sm" variant="ghost" onClick={onDetails}>
            <Info /> Details
          </Button>
          <PublicationActions item={item} provider={provider} savedId={savedId} collectionId={collectionId} onSaved={onSaved} />
        </div>
      </CardContent>
    </Card>
  );
}
