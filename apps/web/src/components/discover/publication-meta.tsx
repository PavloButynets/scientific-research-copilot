import { ExternalLink, Quote, Unlock } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { SearchResultItem } from "@/lib/api/types";
import { doiUrl, formatNumber } from "@/lib/utils/format";

export function PublicationMeta({ item }: { item: SearchResultItem }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
      {item.publication_year && <span className="font-medium text-foreground">{item.publication_year}</span>}
      {item.venue && <span className="max-w-xs truncate italic">{item.venue}</span>}
      {item.citation_count !== null && (
        <span className="inline-flex items-center gap-1">
          <Quote className="size-3" /> {formatNumber(item.citation_count)} citations
        </span>
      )}
      {item.doi && (
        <a href={doiUrl(item.doi)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
          DOI <ExternalLink className="size-3" />
        </a>
      )}
      {item.is_open_access && (
        <Badge variant="secondary" className="gap-1 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">
          <Unlock className="size-3" /> Open access
        </Badge>
      )}
      {item.open_access_pdf_url && <Badge variant="outline">PDF available</Badge>}
    </div>
  );
}
