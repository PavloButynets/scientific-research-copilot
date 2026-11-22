"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { FileUp, Loader2 } from "lucide-react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";
import { SimpleSelect } from "@/components/shared/simple-select";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { errorMessage } from "@/lib/api/client";
import { useCollections, useUploadDocument } from "@/lib/api/hooks";

const MAX_MB = 50;

const schema = z.object({
  file: z
    .custom<File | null>((v) => v === null || (typeof File !== "undefined" && v instanceof File))
    .refine((f): f is File => f instanceof File, "Choose a PDF file")
    .refine((f) => !f || f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf"), "Only PDF files are supported")
    .refine((f) => !f || f.size <= MAX_MB * 1024 * 1024, `File must be at most ${MAX_MB} MB`),
  title: z.string().trim().max(500),
  collection_id: z.string(),
});
type Values = z.input<typeof schema>;

export function UploadDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const upload = useUploadDocument();
  const collections = useCollections();
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { file: null, title: "", collection_id: "" } });
  const { errors } = form.formState;

  const onSubmit = (v: Values) => {
    if (!v.file) return;
    upload.mutate(
      { file: v.file, title: v.title || undefined, collection_id: v.collection_id || undefined },
      {
        onSuccess: (doc) => {
          toast.success("Upload accepted — processing started", { description: doc.title });
          form.reset();
          onOpenChange(false);
        },
        onError: (e) => toast.error("Upload failed", { description: errorMessage(e) }),
      },
    );
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4" noValidate>
          <DialogHeader>
            <DialogTitle>Upload PDF</DialogTitle>
            <DialogDescription>The PDF is parsed, split into section-aware chunks and embedded for retrieval.</DialogDescription>
          </DialogHeader>
          <div className="space-y-1.5">
            <Label htmlFor="u-file">PDF file</Label>
            <Controller
              control={form.control}
              name="file"
              render={({ field }) => (
                <Input
                  id="u-file"
                  type="file"
                  accept="application/pdf,.pdf"
                  aria-invalid={!!errors.file}
                  onBlur={field.onBlur}
                  onChange={(e) => field.onChange(e.target.files?.[0] ?? null)}
                />
              )}
            />
            {errors.file && <p className="text-xs text-destructive">{String(errors.file.message)}</p>}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="u-title">Title (optional)</Label>
            <Input id="u-title" placeholder="Defaults to the PDF metadata / file name" {...form.register("title")} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="u-coll">Add to collection (optional)</Label>
            <Controller
              control={form.control}
              name="collection_id"
              render={({ field }) => (
                <SimpleSelect
                  id="u-coll"
                  value={field.value}
                  onChange={(v) => field.onChange(v === "__none" ? "" : v)}
                  placeholder="No collection"
                  options={[{ value: "__none", label: "No collection" }, ...(collections.data ?? []).map((c) => ({ value: c.id, label: c.name }))]}
                />
              )}
            />
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)} disabled={upload.isPending}>
              Cancel
            </Button>
            <Button type="submit" disabled={upload.isPending}>
              {upload.isPending ? <Loader2 className="animate-spin" /> : <FileUp />} Upload
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
