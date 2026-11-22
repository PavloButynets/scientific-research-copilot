"use client";

import { useState } from "react";
import { PageHeader } from "@/components/layout/page-header";
import { ExperimentalBadge } from "@/components/shared/status-badges";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ComparePanel } from "./compare-panel";
import { ExperimentsPanel } from "./experiments-panel";

export function LabView() {
  const [tab, setTab] = useState("compare");
  return (
    <>
      <PageHeader
        title={
          <span className="flex items-center gap-2">
            Optimization Lab <ExperimentalBadge />
          </span>
        }
        description="Compare RAG context-selection algorithms — Top-K, Budgeted Top-K, MMR and the experimental SA-BCRAG — under a token budget."
      />
      <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
        <TabsList>
          <TabsTrigger value="compare">Interactive comparison</TabsTrigger>
          <TabsTrigger value="experiments">Experiments</TabsTrigger>
        </TabsList>
        <TabsContent value="compare" className="pt-4">
          <ComparePanel />
        </TabsContent>
        <TabsContent value="experiments" className="pt-4">
          <ExperimentsPanel />
        </TabsContent>
      </Tabs>
    </>
  );
}
