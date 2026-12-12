"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  ClipboardCheck, FileStack, GitCompareArrows, History, LayoutGrid, LogOut, Menu, Search, Settings, ShieldCheck, Upload, X,
} from "lucide-react";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { Spinner } from "@/components/ui/misc";

const GROUPS = [
  { label: null, items: [{ href: "/", label: "Dashboard", icon: LayoutGrid }] },
  {
    label: "Documents",
    items: [
      { href: "/upload", label: "Upload", icon: Upload },
      { href: "/documents", label: "Document Library", icon: FileStack },
      { href: "/search", label: "Search", icon: Search },
    ],
  },
  {
    label: "Assurance",
    items: [
      { href: "/validation", label: "Validation Center", icon: ShieldCheck },
      { href: "/verification", label: "Verification", icon: GitCompareArrows },
      { href: "/review", label: "Manual Review", icon: ClipboardCheck },
    ],
  },
  {
    label: "System",
    items: [
      { href: "/history", label: "Processing History", icon: History },
      { href: "/settings", label: "Settings", icon: Settings },
    ],
  },
];

function isActivePath(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!loading && !user) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [loading, user, router, pathname]);

  useEffect(() => setOpen(false), [pathname]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  if (loading || !user) {
    return (
      <div className="flex h-screen items-center justify-center">
        <Spinner className="h-5 w-5" />
      </div>
    );
  }

  const current = GROUPS.flatMap((g) => g.items).find((i) => isActivePath(pathname, i.href));

  return (
    <div className="flex min-h-screen">
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-border bg-white transition-transform duration-150 lg:translate-x-0",
          open ? "translate-x-0 shadow-pop" : "-translate-x-full",
        )}
      >
        <div className="flex h-14 items-center justify-between px-4">
          <Link href="/" className="flex items-center gap-2">
            <span aria-hidden className="flex h-6 w-6 items-center justify-center rounded bg-brand-600 text-2xs font-semibold text-white">D</span>
            <span className="text-[14px] font-semibold text-ink-900">DocuMind</span>
          </Link>
          <button onClick={() => setOpen(false)} aria-label="Close navigation" className="rounded p-1 text-ink-500 hover:bg-ink-50 lg:hidden">
            <X className="h-4 w-4" />
          </button>
        </div>
        <nav className="flex-1 overflow-y-auto px-2 pb-4 scrollbar-thin" aria-label="Main">
          {GROUPS.map((group) => (
            <div key={group.label ?? "root"} className="mt-3 first:mt-1">
              {group.label ? <p className="px-2 pb-1 text-2xs font-medium uppercase tracking-wider text-ink-400">{group.label}</p> : null}
              <ul className="flex flex-col gap-px">
                {group.items.map(({ href, label, icon: Icon }) => {
                  const active = isActivePath(pathname, href);
                  return (
                    <li key={href}>
                      <Link
                        href={href}
                        aria-current={active ? "page" : undefined}
                        className={cn(
                          "flex h-8 items-center gap-2.5 rounded-md px-2 text-[13px] transition-colors",
                          active ? "bg-brand-50 font-medium text-brand-800" : "text-ink-700 hover:bg-ink-50 hover:text-ink-900",
                        )}
                      >
                        <Icon className={cn("h-4 w-4", active ? "text-brand-600" : "text-ink-400")} />
                        {label}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>
        <div className="border-t border-border px-4 py-3">
          <p className="truncate text-[13px] font-medium text-ink-900">{user.full_name || user.email}</p>
          <div className="mt-0.5 flex items-center justify-between">
            <p className="truncate text-xs capitalize text-ink-500">{user.role}</p>
            <button onClick={logout} className="flex items-center gap-1.5 text-xs text-ink-500 hover:text-ink-900">
              <LogOut className="h-3.5 w-3.5" /> Sign out
            </button>
          </div>
        </div>
      </aside>
      {open ? <div className="fixed inset-0 z-30 bg-ink-950/20 lg:hidden" onClick={() => setOpen(false)} aria-hidden /> : null}
      <div className="flex min-w-0 flex-1 flex-col lg:pl-60">
        <header className="sticky top-0 z-20 flex h-12 items-center gap-2 border-b border-border bg-white px-3 lg:hidden">
          <button onClick={() => setOpen(true)} aria-label="Open navigation" aria-expanded={open} className="rounded p-1.5 text-ink-700 hover:bg-ink-50">
            <Menu className="h-5 w-5" />
          </button>
          <span className="text-[13px] font-medium text-ink-900">{current?.label ?? "DocuMind"}</span>
        </header>
        <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-5 sm:px-6 lg:px-8 lg:py-6">{children}</main>
      </div>
    </div>
  );
}
