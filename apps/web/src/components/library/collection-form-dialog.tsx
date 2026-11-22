"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { errorMessage } from "@/lib/api/client";
import { useCreateCollection, useUpdateCollection } from "@/lib/api/hooks";
import type { Collection } from "@/lib/api/types";

const schema = z.object({
  name: z.string().trim().min(1, "Name is required").max(200, "At most 200 characters"),
  description: z.string().trim().max(5000, "At most 5000 characters"),
});
type Values = z.infer<typeof schema>;

/** Create (no `collection`) or edit an existing collection. Remount via `key` to reset defaults. */
export function CollectionFormDialog({
  open,
  onOpenChange,
  collection,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  collection?: Collection | null;
}) {
  const create = useCreateCollection();
  const update = useUpdateCollection();
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    values: { name: collection?.name ?? "", description: collection?.description ?? "" },
  });
  const pending = create.isPending || update.isPending;
  const { errors } = form.formState;

  const onSubmit = (v: Values) => {
    const body = { name: v.name, description: v.description || null };
    const opts = {
      onSuccess: () => {
        toast.success(collection ? "Collection updated" : "Collection created");
        form.reset();
        onOpenChange(false);
      },
      onError: (e: unknown) => toast.error("Could not save collection", { description: errorMessage(e) }),
    };
    if (collection) update.mutate({ id: collection.id, ...body }, opts);
    else create.mutate(body, opts);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4" noValidate>
          <DialogHeader>
            <DialogTitle>{collection ? "Edit collection" : "New collection"}</DialogTitle>
            <DialogDescription>Collections scope analysis questions and experiments to a set of papers.</DialogDescription>
          </DialogHeader>
          <div className="space-y-1.5">
            <Label htmlFor="c-name">Name</Label>
            <Input id="c-name" autoFocus aria-invalid={!!errors.name} {...form.register("name")} />
            {errors.name && <p className="text-xs text-destructive">{errors.name.message}</p>}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="c-desc">Description (optional)</Label>
            <Textarea id="c-desc" rows={3} aria-invalid={!!errors.description} {...form.register("description")} />
            {errors.description && <p className="text-xs text-destructive">{errors.description.message}</p>}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)} disabled={pending}>
              Cancel
            </Button>
            <Button type="submit" disabled={pending}>
              {pending && <Loader2 className="animate-spin" />} {collection ? "Save changes" : "Create"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
