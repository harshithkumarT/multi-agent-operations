export function JsonBlock({ label, value }: { label: string; value: unknown }) {
  if (value === null || value === undefined) return null;
  return (
    <details className="group rounded-md border border-slate-200">
      <summary className="cursor-pointer select-none px-3 py-1.5 text-xs font-medium text-slate-600 group-open:border-b group-open:border-slate-200">
        {label}
      </summary>
      <pre className="max-h-72 overflow-auto bg-slate-50 p-3 text-xs leading-relaxed text-slate-800">
        {JSON.stringify(value, null, 2)}
      </pre>
    </details>
  );
}
