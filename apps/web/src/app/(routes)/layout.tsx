import { AppSidebar, MobileNav } from "@/components/layout/app-sidebar";
import { ClientGate } from "@/components/shared/client-gate";
import { ListSkeleton } from "@/components/shared/states";

export default function RoutesLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <div className="flex min-h-svh w-full">
      <AppSidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <MobileNav />
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          <ClientGate fallback={<ListSkeleton rows={4} />}>{children}</ClientGate>
        </main>
      </div>
    </div>
  );
}
