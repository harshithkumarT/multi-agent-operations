"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTransition } from "react";

import { humanize } from "../../lib/format";
import {
  TICKET_CATEGORIES,
  TICKET_PRIORITIES,
  TICKET_STATUSES,
} from "../../types/api";

const SELECTS = [
  { name: "status", label: "Status", options: TICKET_STATUSES },
  { name: "priority", label: "Priority", options: TICKET_PRIORITIES },
  { name: "category", label: "Category", options: TICKET_CATEGORIES },
] as const;

const inputClass =
  "rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm focus:border-slate-500 focus:outline-none";

/** Filters live in the URL, so views are shareable and survive reloads. */
export function TicketFilters() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [pending, startTransition] = useTransition();

  function apply(updates: Record<string, string>) {
    const params = new URLSearchParams(searchParams.toString());
    for (const [key, value] of Object.entries(updates)) {
      if (value) params.set(key, value);
      else params.delete(key);
    }
    params.delete("cursor");
    startTransition(() => router.replace(`${pathname}?${params.toString()}`));
  }

  return (
    <form
      role="search"
      className="flex flex-wrap items-end gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        const q = new FormData(event.currentTarget).get("q");
        apply({ q: typeof q === "string" ? q.trim() : "" });
      }}
    >
      <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
        Search subject
        <input
          name="q"
          type="search"
          maxLength={100}
          defaultValue={searchParams.get("q") ?? ""}
          className={`${inputClass} w-64`}
          placeholder="e.g. refund"
        />
      </label>
      {SELECTS.map(({ name, label, options }) => (
        <label key={name} className="flex flex-col gap-1 text-xs font-medium text-slate-600">
          {label}
          <select
            name={name}
            value={searchParams.get(name) ?? ""}
            onChange={(event) => apply({ [name]: event.target.value })}
            className={inputClass}
          >
            <option value="">All</option>
            {options.map((option) => (
              <option key={option} value={option}>
                {humanize(option)}
              </option>
            ))}
          </select>
        </label>
      ))}
      <label className="flex items-center gap-2 pb-2 text-sm text-slate-700">
        <input
          type="checkbox"
          checked={searchParams.get("sla_breached") === "true"}
          onChange={(event) => apply({ sla_breached: event.target.checked ? "true" : "" })}
        />
        SLA breached only
      </label>
      {pending && <span className="pb-2 text-xs text-slate-500">Updating…</span>}
    </form>
  );
}
