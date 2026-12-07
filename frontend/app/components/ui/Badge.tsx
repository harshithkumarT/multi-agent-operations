import type {
  AgentAction,
  RunStatus,
  TicketPriority,
  TicketStatus,
} from "../../types/api";
import { humanize } from "../../lib/format";

export type Tone = "neutral" | "info" | "success" | "warning" | "danger" | "accent";

const TONES: Record<Tone, string> = {
  neutral: "bg-slate-100 text-slate-700 ring-slate-200",
  info: "bg-sky-50 text-sky-700 ring-sky-200",
  success: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  warning: "bg-amber-50 text-amber-800 ring-amber-200",
  danger: "bg-rose-50 text-rose-700 ring-rose-200",
  accent: "bg-violet-50 text-violet-700 ring-violet-200",
};

export function Badge({ tone = "neutral", children }: { tone?: Tone; children: React.ReactNode }) {
  return (
    <span
      className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset whitespace-nowrap ${TONES[tone]}`}
    >
      {children}
    </span>
  );
}

const STATUS_TONE: Record<TicketStatus, Tone> = {
  open: "info",
  pending_customer: "warning",
  escalated: "danger",
  resolved: "success",
  closed: "neutral",
};

const PRIORITY_TONE: Record<TicketPriority, Tone> = {
  low: "neutral",
  medium: "info",
  high: "warning",
  urgent: "danger",
};

const RUN_TONE: Record<RunStatus, Tone> = {
  queued: "neutral",
  running: "info",
  succeeded: "success",
  failed: "danger",
};

const ACTION_TONE: Record<AgentAction, Tone> = {
  resolve: "success",
  request_info: "warning",
  escalate: "danger",
};

export const StatusBadge = ({ status }: { status: TicketStatus }) => (
  <Badge tone={STATUS_TONE[status]}>{humanize(status)}</Badge>
);

export const PriorityBadge = ({ priority }: { priority: TicketPriority }) => (
  <Badge tone={PRIORITY_TONE[priority]}>{humanize(priority)}</Badge>
);

export const RunStatusBadge = ({ status }: { status: RunStatus }) => (
  <Badge tone={RUN_TONE[status]}>{humanize(status)}</Badge>
);

export const ActionBadge = ({ action }: { action: AgentAction | null }) =>
  action ? <Badge tone={ACTION_TONE[action]}>{humanize(action)}</Badge> : <span>—</span>;

export const SlaBadge = ({ breached }: { breached: boolean }) =>
  breached ? <Badge tone="danger">SLA breached</Badge> : null;
