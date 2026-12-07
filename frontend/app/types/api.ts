// Mirrors backend/app/schemas/api.py. Keep in sync with the OpenAPI document
// (GET /openapi.json) when the backend contract changes.

export const TICKET_STATUSES = [
  "open",
  "pending_customer",
  "escalated",
  "resolved",
  "closed",
] as const;
export const TICKET_PRIORITIES = ["low", "medium", "high", "urgent"] as const;
export const TICKET_CATEGORIES = ["billing", "order", "support"] as const;

export type TicketStatus = (typeof TICKET_STATUSES)[number];
export type TicketPriority = (typeof TICKET_PRIORITIES)[number];
export type TicketCategory = (typeof TICKET_CATEGORIES)[number];
export type Specialist = TicketCategory;
export type AgentAction = "resolve" | "request_info" | "escalate";
export type RunStatus = "queued" | "running" | "succeeded" | "failed";
export type StepStatus = "ok" | "error";
export type HandoffStatus = "pending" | "accepted";
export type EventType =
  | "ticket.created"
  | "ticket.updated"
  | "ticket.status_changed"
  | "ticket.assigned"
  | "run.requested"
  | "run.completed"
  | "run.failed"
  | "handoff.created"
  | "handoff.accepted";

/** ISO-8601 timestamp in UTC. */
export type Timestamp = string;

export interface Ticket {
  id: number;
  subject: string;
  message: string;
  category: TicketCategory;
  priority: TicketPriority;
  status: TicketStatus;
  requester_email: string | null;
  assignee: string | null;
  routed_to: Specialist | null;
  resolution_summary: string | null;
  sla_due_at: Timestamp;
  sla_breached: boolean;
  resolved_at: Timestamp | null;
  created_at: Timestamp;
  updated_at: Timestamp;
  version: number;
  allowed_transitions: TicketStatus[];
}

export interface TicketPage {
  items: Ticket[];
  next_cursor: string | null;
}

export interface TicketCreate {
  subject: string;
  message: string;
  category: TicketCategory;
  priority: TicketPriority;
  requester_email?: string | null;
}

export interface TicketUpdate {
  subject?: string;
  category?: TicketCategory;
  priority?: TicketPriority;
  status?: TicketStatus;
  resolution_summary?: string | null;
  note?: string | null;
}

export interface Step {
  seq: number;
  name: string;
  status: StepStatus;
  started_at: Timestamp;
  duration_ms: number;
  input: unknown;
  output: unknown;
  error: string | null;
  prompt_tokens: number;
  completion_tokens: number;
}

export interface Run {
  id: string;
  ticket_id: number;
  status: RunStatus;
  requested_by: string;
  attempts: number;
  max_attempts: number;
  route: Specialist | null;
  route_confidence: number | null;
  proposed_action: AgentAction | null;
  final_action: AgentAction | null;
  action_confidence: number | null;
  guardrails_triggered: string[];
  customer_reply: string | null;
  internal_note: string | null;
  error: string | null;
  prompt_tokens: number;
  completion_tokens: number;
  /** Decimal serialised as a string to avoid float rounding. */
  cost_usd: string;
  latency_ms: number | null;
  created_at: Timestamp;
  started_at: Timestamp | null;
  finished_at: Timestamp | null;
}

export interface RunDetail extends Run {
  steps: Step[];
}

export interface Handoff {
  id: number;
  ticket_id: number;
  run_id: string | null;
  from_actor: string;
  reason: string;
  status: HandoffStatus;
  accepted_by: string | null;
  created_at: Timestamp;
  accepted_at: Timestamp | null;
}

export interface TicketEvent {
  id: number;
  ticket_id: number;
  type: EventType;
  actor: string;
  data: Record<string, unknown>;
  note: string | null;
  created_at: Timestamp;
}

export interface RunStats {
  total: number;
  succeeded: number;
  failed: number;
  in_flight: number;
  automation_rate: number | null;
  escalation_rate: number | null;
  guardrail_override_rate: number | null;
  latency_p50_ms: number | null;
  latency_p95_ms: number | null;
  total_cost_usd: string;
  top_guardrails: Record<string, number>;
}

export interface Stats {
  tickets_by_status: Record<TicketStatus, number>;
  open_sla_breached: number;
  pending_handoffs: number;
  runs: RunStats;
}

/** RFC 9457 problem details, as returned by every backend error. */
export interface Problem {
  type?: string;
  title?: string;
  status: number;
  code: string;
  detail: string;
  instance?: string;
  request_id?: string | null;
  errors?: { loc: (string | number)[]; msg: string; type: string }[];
  [extra: string]: unknown;
}
