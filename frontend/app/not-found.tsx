import { ButtonLink } from "./components/ui/Button";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-lg rounded-lg border border-slate-200 bg-white p-6">
      <h1 className="text-lg font-semibold text-slate-900">Not found</h1>
      <p className="mt-2 text-sm text-slate-600">
        That ticket or run does not exist, or the link is out of date.
      </p>
      <div className="mt-4">
        <ButtonLink href="/tickets" variant="secondary">
          Back to tickets
        </ButtonLink>
      </div>
    </div>
  );
}
