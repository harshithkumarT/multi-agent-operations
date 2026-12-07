export function ConfigNotice({ missing }: { missing: string[] }) {
  return (
    <div role="alert" className="mx-auto max-w-xl rounded-lg border border-amber-200 bg-white p-6">
      <h1 className="text-lg font-semibold text-slate-900">Backend connection is not configured</h1>
      <p className="mt-2 text-sm text-slate-600">
        This deployment is missing these server-side environment variables:
      </p>
      <ul className="mt-2 list-disc pl-5 font-mono text-sm text-slate-800">
        {missing.map((name) => (
          <li key={name}>{name}</li>
        ))}
      </ul>
      <p className="mt-3 text-sm text-slate-600">
        Set them in the hosting provider&apos;s project settings and redeploy. Do not prefix them
        with <code className="font-mono">NEXT_PUBLIC_</code>: the API key must stay on the server.
      </p>
    </div>
  );
}
