import type { Step } from "../../types/api";
import { formatMs } from "../../lib/format";
import { Badge } from "../ui/Badge";
import { JsonBlock } from "../ui/JsonBlock";

/**
 * Pipeline steps laid out on a shared time axis, so where the latency went
 * (almost always the model calls) is visible at a glance.
 */
export function StepWaterfall({ steps }: { steps: Step[] }) {
  if (steps.length === 0) return null;
  const origin = new Date(steps[0].started_at).getTime();
  const end = Math.max(
    ...steps.map((s) => new Date(s.started_at).getTime() - origin + s.duration_ms),
  );
  const total = Math.max(end, 1);

  return (
    <ol className="space-y-3">
      {steps.map((step) => {
        const offset = new Date(step.started_at).getTime() - origin;
        const left = (offset / total) * 100;
        const width = Math.max((step.duration_ms / total) * 100, 0.75);
        const failed = step.status === "error";
        const tokens = step.prompt_tokens + step.completion_tokens;
        return (
          <li key={step.seq} className="rounded-md border border-slate-200 p-3">
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <span className="w-6 text-xs text-slate-400">{step.seq}</span>
              <span className="w-44 font-mono text-xs font-medium text-slate-800">{step.name}</span>
              <Badge tone={failed ? "danger" : "success"}>{step.status}</Badge>
              <div
                className="relative h-2 min-w-40 flex-1 rounded bg-slate-100"
                role="img"
                aria-label={`${step.name} took ${formatMs(step.duration_ms)}`}
              >
                <div
                  className={`absolute inset-y-0 rounded ${failed ? "bg-rose-500" : "bg-slate-700"}`}
                  style={{ left: `${left}%`, width: `${Math.min(width, 100 - left)}%` }}
                />
              </div>
              <span className="w-20 text-right text-xs tabular-nums text-slate-600">
                {formatMs(step.duration_ms)}
              </span>
              {tokens > 0 && (
                <span className="text-xs tabular-nums text-slate-500">{tokens} tok</span>
              )}
            </div>
            {step.error && (
              <p className="mt-2 rounded bg-rose-50 p-2 font-mono text-xs text-rose-700">{step.error}</p>
            )}
            <div className="mt-2 grid gap-2 md:grid-cols-2">
              <JsonBlock label="Input" value={step.input} />
              <JsonBlock label="Output" value={step.output} />
            </div>
          </li>
        );
      })}
    </ol>
  );
}
