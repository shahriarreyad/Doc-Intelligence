"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  BarChart3, ClipboardCheck, FileSearch, FileStack, GitCompareArrows, History, LogOut, Menu, Search, Settings, ShieldCheck, UploadCloud, X,
} from "lucide-react";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { Spinner } from "@/components/ui/misc";

const NAV = [
  { href: "/", label: "Dashboard", icon: BarChart3 },
  { href: "/upload", label: "Upload", icon: UploadCloud },
  { href: "/documents", label: "Document Library", icon: FileStack },
  { href: "/validation", label: "Validation Center", icon: ShieldCheck },
  { href: "/verification", label: "Verification", icon: GitCompareArrows },
  { href: "/review", label: "Manual Review", icon: ClipboardCheck },
  { href: "/search", label: "Search", icon: Search },
  { href: "/history", label: "Processing History", icon: History },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!loading && !user) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [loading, user, router, pathname]);

  useEffect(() => setOpen(false), [pathname]);

  if (loading || !user) {
    return (
      <div className="flex h-screen items-center justify-center">
        <Spinner className="h-6 w-6" />
      </div>
    );
  }

  const nav = (
    <nav className="flex flex-col gap-0.5 px-3" aria-label="Main">
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors",
              active ? "bg-white/10 font-medium text-white" : "text-navy-100/80 hover:bg-white/5 hover:text-white",
            )}
          >
            <Icon className={cn("h-4 w-4", active ? "text-teal-400" : "")} />
            {label}
          </Link>
        );
      })}
    </nav>
  );

  return (
    <div className="flex min-h-screen">
      <aside className={cn("fixed inset-y-0 left-0 z-40 flex w-60 flex-col bg-navy-900 py-5 transition-transform lg:translate-x-0", open ? "translate-x-0" : "-translate-x-full")}>
        <Link href="/" className="mb-6 flex items-center gap-2 px-6">
          <span className="flex h-8 w-8 items-center justify-center rounded-md bg-gradient-to-br from-teal-500 to-forest-600 text-white">
            <FileSearch className="h-4 w-4" />
          </span>
          <span className="text-[15px] font-semibold text-white">
            DocuMind <span className="text-teal-400">AI</span>
          </span>
        </Link>
        {nav}
        <div className="mt-auto border-t border-white/10 px-6 pt-4">
          <p className="truncate text-xs font-medium text-white">{user.full_name || user.email}</p>
          <p className="truncate text-[11px] capitalize text-navy-100/60">{user.role}</p>
          <button onClick={logout} className="mt-3 flex items-center gap-2 text-xs text-navy-100/80 hover:text-white">
            <LogOut className="h-3.5 w-3.5" /> Sign out
          </button>
        </div>
      </aside>
      {open ? <div className="fixed inset-0 z-30 bg-navy-950/40 lg:hidden" onClick={() => setOpen(false)} /> : null}
      <div className="flex min-w-0 flex-1 flex-col lg:pl-60">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b bg-background/90 px-4 backdrop-blur lg:hidden">
          <button onClick={() => setOpen(!open)} aria-label="Toggle navigation" className="rounded p-1.5 hover:bg-muted">
            {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
          <span className="font-semibold text-navy-900">DocuMind AI</span>
        </header>
        <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-6 sm:px-6 lg:px-8">{children}</main>
      </div>
    </div>
  );
}
