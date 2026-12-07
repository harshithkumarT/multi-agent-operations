import type { NextRequest } from "next/server";

// Backend-for-frontend proxy. The browser talks only to this origin; the
// backend API key is attached here, on the server, and never shipped to the
// client bundle. Only the versioned public API is reachable through it.

const FORWARDED_REQUEST_HEADERS = [
  "content-type",
  "accept",
  "if-match",
  "idempotency-key",
  "x-request-id",
] as const;

const FORWARDED_RESPONSE_HEADERS = [
  "content-type",
  "etag",
  "location",
  "retry-after",
  "x-request-id",
] as const;

const UPSTREAM_TIMEOUT_MS = 15_000;

function problem(status: number, code: string, detail: string): Response {
  return Response.json(
    { title: code, status, code, detail },
    { status, headers: { "content-type": "application/problem+json" } },
  );
}

async function proxy(
  request: NextRequest,
  ctx: RouteContext<"/api/backend/[...path]">,
): Promise<Response> {
  const { path } = await ctx.params;
  const joined = path.join("/");
  if (!joined.startsWith("api/v1/") || path.some((p) => p === ".." || p === ".")) {
    return problem(404, "not_found", "Unknown API path");
  }

  const baseUrl = process.env.BACKEND_URL?.replace(/\/$/, "");
  const apiKey = process.env.BACKEND_API_KEY;
  if (!baseUrl || !apiKey) {
    return problem(500, "misconfigured", "Backend connection is not configured");
  }

  const headers = new Headers({ "X-API-Key": apiKey });
  for (const name of FORWARDED_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }

  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  let upstream: Response;
  try {
    upstream = await fetch(`${baseUrl}/${joined}${request.nextUrl.search}`, {
      method: request.method,
      headers,
      body: hasBody ? await request.text() : undefined,
      cache: "no-store",
      signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS),
    });
  } catch {
    return problem(502, "backend_unreachable", "The operations API is not reachable");
  }

  const responseHeaders = new Headers();
  for (const name of FORWARDED_RESPONSE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as PUT };
