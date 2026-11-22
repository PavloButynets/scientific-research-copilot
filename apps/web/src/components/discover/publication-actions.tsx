"use client";

import { Check, Download, Loader2, Plus } from "lucide-react";
import { toast } from "sonner";
import { Hint } from "@/components/shared/hint";
import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api/client";
import { useSavePublication } from "@/lib/api/hooks";
import type { Provider, SearchResultItem } from "@/lib/api/types";

export function PublicationActions({
  item,
  provider,
  savedId,
  collectionId,
  onSaved,
}: {
  item: SearchResultItem;
  provider: Provider;
  savedId: string | null;
  collectionId: string;
  onSaved: (externalId: string, id: string) => void;
}) {
  const save = useSavePublication();
  const hasPdf = !!item.open_access_pdf_url;

  const run = (ingest: boolean) =>
    save.mutate(
      { provider, external_id: item.external_id, collection_id: collectionId || null, ingest_pdf: ingest },
      {
        onSuccess: (p) => {
          onSaved(item.external_id, p.id);
          toast.success(ingest ? "Saved — PDF import started" : "Saved to library", { description: p.title });
        },
        onError: (e) => toast.error("Could not save publication", { description: errorMessage(e) }),
      },
    );

  if (savedId)
    return (
      <Button variant="secondary" size="sm" disabled>
        <Check /> Saved
      </Button>
    );

  return (
    <div className="flex flex-wrap gap-2">
      <Button size="sm" variant="outline" disabled={save.isPending} onClick={() => run(false)}>
        {save.isPending && !save.variables?.ingest_pdf ? <Loader2 className="animate-spin" /> : <Plus />} Save
      </Button>
      <Hint content={hasPdf ? undefined : "No open-access PDF available for this publication"}>
        <Button size="sm" disabled={!hasPdf || save.isPending} onClick={() => run(true)}>
          {save.isPending && save.variables?.ingest_pdf ? <Loader2 className="animate-spin" /> : <Download />} Save & import PDF
        </Button>
      </Hint>
    </div>
  );
}
