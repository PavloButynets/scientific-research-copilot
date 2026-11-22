"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { PageHeader } from "@/components/layout/page-header";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { CollectionsTab } from "./collections-tab";
import { DocumentsTab } from "./documents-tab";
import { PublicationsTab } from "./publications-tab";

const TABS = ["publications", "collections", "documents"] as const;
type Tab = (typeof TABS)[number];

export function LibraryView() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const raw = params.get("tab");
  const tab: Tab = TABS.includes(raw as Tab) ? (raw as Tab) : "publications";

  return (
    <>
      <PageHeader title="Library" description="Saved publications, research collections and ingested PDF documents." />
      <Tabs value={tab} onValueChange={(v) => router.replace(`${pathname}?tab=${String(v)}`, { scroll: false })}>
        <TabsList>
          <TabsTrigger value="publications">Publications</TabsTrigger>
          <TabsTrigger value="collections">Collections</TabsTrigger>
          <TabsTrigger value="documents">Documents</TabsTrigger>
        </TabsList>
        <TabsContent value="publications" className="pt-4">
          <PublicationsTab />
        </TabsContent>
        <TabsContent value="collections" className="pt-4">
          <CollectionsTab />
        </TabsContent>
        <TabsContent value="documents" className="pt-4">
          <DocumentsTab />
        </TabsContent>
      </Tabs>
    </>
  );
}
