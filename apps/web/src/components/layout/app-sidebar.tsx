"use client";

import { BookOpen, FlaskConical, LayoutDashboard, LogOut, Menu, MessageSquareText, Moon, Search, Sun, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTheme } from "next-themes";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { useIsClient } from "@/components/shared/client-gate";
import { useAuthStatus, useLogout, useSystemInfo } from "@/lib/api/hooks";
import { cn } from "@/lib/utils";

interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  description: string;
}

export const NAV: NavItem[] = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard, description: "Overview & system status" },
  { href: "/discover", label: "Discover", icon: Search, description: "Search publications" },
  { href: "/library", label: "Library", icon: BookOpen, description: "Publications, collections, PDFs" },
  { href: "/analyze", label: "Analyze", icon: MessageSquareText, description: "Evidence-grounded Q&A" },
  { href: "/lab", label: "Optimization Lab", icon: FlaskConical, description: "Compare context selection" },
];

function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav className="flex flex-col gap-1">
      {NAV.map((item) => {
        const active = isActive(pathname, item.href);
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "group flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
              active
                ? "bg-sidebar-accent font-medium text-sidebar-accent-foreground"
                : "text-sidebar-foreground/75 hover:bg-sidebar-accent/60 hover:text-sidebar-foreground",
            )}
          >
            <item.icon className={cn("size-4 shrink-0", active ? "text-primary" : "")} />
            <span className="flex flex-col leading-tight">
              <span>{item.label}</span>
              <span className="text-[11px] font-normal text-muted-foreground">{item.description}</span>
            </span>
          </Link>
        );
      })}
    </nav>
  );
}

function Brand() {
  return (
    <Link href="/" className="flex items-center gap-2 px-2">
      <div className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
        <FlaskConical className="size-4" />
      </div>
      <div className="leading-tight">
        <p className="text-sm font-semibold">Research Copilot</p>
        <p className="text-[11px] text-muted-foreground">Scientific RAG workbench</p>
      </div>
    </Link>
  );
}

function SystemFooter() {
  const q = useSystemInfo();
  const isClient = useIsClient();
  const data = isClient ? q.data : undefined;
  const isError = isClient && q.isError;
  const { resolvedTheme, setTheme } = useTheme();
  const auth = useAuthStatus();
  const logout = useLogout();
  return (
    <div className="space-y-2 border-t pt-3">
      <div className="flex items-center gap-2 px-2 text-xs text-muted-foreground">
        <span
          className={cn(
            "size-2 rounded-full",
            isError ? "bg-destructive" : !data ? "bg-muted-foreground/40" : data.llm_configured ? "bg-emerald-500" : "bg-amber-500",
          )}
        />
        {isError ? "API unreachable" : !data ? "Connecting…" : data.llm_configured ? `LLM: ${data.llm_model ?? data.llm_provider}` : "Extractive mode (no LLM)"}
      </div>
      <Button
        variant="ghost"
        size="sm"
        className="w-full justify-start"
        onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
      >
        <Sun className="hidden dark:block" />
        <Moon className="dark:hidden" />
        Toggle theme
      </Button>
      {auth.data?.auth_required && (
        <Button variant="ghost" size="sm" className="w-full justify-start" disabled={logout.isPending} onClick={() => logout.mutate()}>
          <LogOut />
          Sign out
        </Button>
      )}
    </div>
  );
}

export function AppSidebar() {
  return (
    <aside className="sticky top-0 hidden h-svh w-64 shrink-0 flex-col gap-6 border-r bg-sidebar p-4 lg:flex">
      <Brand />
      <div className="flex-1 overflow-y-auto">
        <NavLinks />
      </div>
      <SystemFooter />
    </aside>
  );
}

export function MobileNav() {
  const [open, setOpen] = useState(false);
  return (
    <header className="sticky top-0 z-30 flex items-center gap-2 border-b bg-background/90 px-4 py-2 backdrop-blur lg:hidden">
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetTrigger render={<Button variant="ghost" size="icon" aria-label="Open navigation" />}>
          <Menu />
        </SheetTrigger>
        <SheetContent side="left" className="flex w-72 flex-col gap-6 bg-sidebar p-4">
          <SheetTitle className="sr-only">Navigation</SheetTitle>
          <Brand />
          <div className="flex-1">
            <NavLinks onNavigate={() => setOpen(false)} />
          </div>
          <SystemFooter />
        </SheetContent>
      </Sheet>
      <Brand />
    </header>
  );
}
