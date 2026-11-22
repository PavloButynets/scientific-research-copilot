import type { Metadata } from "next";
import { Suspense } from "react";
import { AnalyzeView } from "@/components/analyze/analyze-view";
import { ListSkeleton } from "@/components/shared/states";

export const metadata: Metadata = { title: "Analyze" };

export default function AnalyzePage() {
  return (
    <Suspense fallback={<ListSkeleton rows={3} />}>
      <AnalyzeView />
    </Suspense>
  );
}
