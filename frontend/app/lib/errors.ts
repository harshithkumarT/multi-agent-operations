import type { Problem } from "../types/api";

/** An error response from the backend, carrying its problem details. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly problem: Problem;

  constructor(problem: Problem) {
    super(problem.detail || problem.title || `Request failed (${problem.status})`);
    this.name = "ApiError";
    this.status = problem.status;
    this.code = problem.code;
    this.requestId = problem.request_id ?? null;
    this.problem = problem;
  }

  /** Field-level validation messages keyed by the last element of `loc`. */
  fieldErrors(): Record<string, string> {
    const out: Record<string, string> = {};
    for (const err of this.problem.errors ?? []) {
      const field = String(err.loc[err.loc.length - 1]);
      out[field] ??= err.msg;
    }
    return out;
  }
}

export async function toApiError(response: Response): Promise<ApiError> {
  let body: Partial<Problem> = {};
  try {
    body = (await response.json()) as Partial<Problem>;
  } catch {
    // Non-JSON error body (e.g. a platform 502 page); fall through to defaults.
  }
  return new ApiError({
    ...body,
    status: response.status,
    code: body.code ?? "http_error",
    detail: body.detail ?? response.statusText,
    request_id: body.request_id ?? response.headers.get("x-request-id"),
  });
}

/** Human readable message for any thrown value. */
export function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 412) {
      return "This ticket was modified by someone else. Reload to see the latest version.";
    }
    return error.message;
  }
  return error instanceof Error ? error.message : "Something went wrong";
}
