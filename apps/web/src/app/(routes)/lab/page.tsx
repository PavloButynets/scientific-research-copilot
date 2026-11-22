import type { Metadata } from "next";
import { LabView } from "@/components/lab/lab-view";

export const metadata: Metadata = { title: "Optimization Lab" };

export default function LabPage() {
  return <LabView />;
}
