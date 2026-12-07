"use client"; // Error boundaries must be Client Components

import { Button } from "./components/ui/Button";

export default function ErrorPage({
  error,
  retry,
}: {
  error: Error & { digest?: string };
  retry: () => void;
}) {
  return (
    <div role="alert" className="mx-auto max-w-lg rounded-lg border border-rose-200 bg-white p-6">
      <h1 className="text-lg font-semibold text-slate-900">This page could not be loaded</h1>
      <p className="mt-2 text-sm text-slate-600">
        The operations API returned an error or is unreachable. Try again in a moment.
      </p>
      {error.digest && (
        <p className="mt-2 font-mono text-xs text-slate-500">Reference: {error.digest}</p>
      )}
      <Button className="mt-4" onClick={() => retry()}>
        Try again
      </Button>
    </div>
  );
}
