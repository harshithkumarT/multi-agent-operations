"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const NAV = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/tickets", label: "Tickets" },
  { href: "/handoffs", label: "Escalation queue" },
  { href: "/tickets/new", label: "New ticket" },
] as const;

function isActive(pathname: string, href: string): boolean {
  if (href === "/tickets") {
    return pathname === "/tickets" || /^\/tickets\/\d+/.test(pathname);
  }
  return pathname === href || pathname.startsWith(`${href}/`);
}

export function Sidebar() {
  const pathname = usePathname();
  return (
    <aside className="flex w-56 shrink-0 flex-col border-r border-slate-200 bg-white">
      <div className="px-5 py-5">
        <p className="text-sm font-semibold text-slate-900">Operations Console</p>
        <p className="text-xs text-slate-500">Multi-agent ticket automation</p>
      </div>
      <nav aria-label="Primary" className="flex flex-col gap-0.5 px-3">
        {NAV.map(({ href, label }) => {
          const active = isActive(pathname, href);
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={`rounded-md px-3 py-2 text-sm ${
                active
                  ? "bg-slate-900 font-medium text-white"
                  : "text-slate-700 hover:bg-slate-100"
              }`}
            >
              {label}
            </Link>
          );
        })}
      </nav>
    </aside>
  );
}
