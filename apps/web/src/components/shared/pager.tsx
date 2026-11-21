"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";

export function Pager({
  page,
  perPage,
  total,
  count,
  onPage,
  disabled,
}: {
  page: number;
  perPage: number;
  total: number | null;
  count: number;
  onPage: (p: number) => void;
  disabled?: boolean;
}) {
  const pages = total !== null ? Math.max(1, Math.ceil(total / perPage)) : null;
  const hasNext = pages !== null ? page < pages : count === perPage;
  if (page === 1 && !hasNext) return null;
  return (
    <div className="flex items-center justify-between pt-2">
      <Button variant="outline" size="sm" disabled={page <= 1 || disabled} onClick={() => onPage(page - 1)}>
        <ChevronLeft /> Previous
      </Button>
      <span className="text-sm text-muted-foreground">
        Page {page}
        {pages !== null && ` of ${pages}`}
      </span>
      <Button variant="outline" size="sm" disabled={!hasNext || disabled} onClick={() => onPage(page + 1)}>
        Next <ChevronRight />
      </Button>
    </div>
  );
}
