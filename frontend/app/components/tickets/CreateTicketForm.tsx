"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { api } from "../../lib/api";
import { ApiError, describeError } from "../../lib/errors";
import { humanize } from "../../lib/format";
import {
  TICKET_CATEGORIES,
  TICKET_PRIORITIES,
  type TicketCategory,
  type TicketCreate,
  type TicketPriority,
} from "../../types/api";
import { Button } from "../ui/Button";
import { ErrorNotice } from "../ui/Card";

// Mirrors the backend TicketCreate constraints so most mistakes are caught
// before a round trip; the server remains the source of truth.
const LIMITS = { subject: [3, 200], message: [1, 10_000] } as const;
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

type Errors = Partial<Record<keyof TicketCreate, string>>;

function validate(input: TicketCreate): Errors {
  const errors: Errors = {};
  const [sMin, sMax] = LIMITS.subject;
  if (input.subject.length < sMin || input.subject.length > sMax) {
    errors.subject = `Subject must be ${sMin}–${sMax} characters`;
  }
  const [mMin, mMax] = LIMITS.message;
  if (input.message.length < mMin || input.message.length > mMax) {
    errors.message = `Message must be ${mMin}–${mMax.toLocaleString()} characters`;
  }
  if (input.requester_email && !EMAIL.test(input.requester_email)) {
    errors.requester_email = "Enter a valid email address";
  }
  return errors;
}

const inputClass =
  "mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-slate-500 focus:outline-none aria-[invalid=true]:border-rose-400";

function FieldError({ id, message }: { id: string; message?: string }) {
  return message ? (
    <p id={id} className="mt-1 text-xs text-rose-600">
      {message}
    </p>
  ) : null;
}

export function CreateTicketForm() {
  const router = useRouter();
  const [errors, setErrors] = useState<Errors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const input: TicketCreate = {
      subject: String(data.get("subject") ?? "").trim(),
      message: String(data.get("message") ?? "").trim(),
      category: data.get("category") as TicketCategory,
      priority: data.get("priority") as TicketPriority,
      requester_email: String(data.get("requester_email") ?? "").trim() || null,
    };

    const clientErrors = validate(input);
    setErrors(clientErrors);
    setFormError(null);
    if (Object.keys(clientErrors).length > 0) return;

    setSubmitting(true);
    try {
      const ticket = await api.createTicket(input);
      router.push(`/tickets/${ticket.id}`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 422) {
        setErrors(err.fieldErrors() as Errors);
      }
      setFormError(describeError(err));
      setSubmitting(false);
    }
  }

  const describedBy = (field: keyof TicketCreate) =>
    errors[field] ? `${field}-error` : undefined;

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <ErrorNotice message={formError} />

      <div>
        <label htmlFor="subject" className="text-sm font-medium text-slate-700">Subject</label>
        <input
          id="subject"
          name="subject"
          required
          maxLength={LIMITS.subject[1]}
          aria-invalid={Boolean(errors.subject)}
          aria-describedby={describedBy("subject")}
          className={inputClass}
        />
        <FieldError id="subject-error" message={errors.subject} />
      </div>

      <div>
        <label htmlFor="message" className="text-sm font-medium text-slate-700">Message</label>
        <textarea
          id="message"
          name="message"
          required
          rows={6}
          maxLength={LIMITS.message[1]}
          aria-invalid={Boolean(errors.message)}
          aria-describedby={describedBy("message")}
          className={inputClass}
        />
        <FieldError id="message-error" message={errors.message} />
      </div>

      <div className="grid gap-5 sm:grid-cols-3">
        <div>
          <label htmlFor="category" className="text-sm font-medium text-slate-700">Category</label>
          <select id="category" name="category" defaultValue="support" className={inputClass}>
            {TICKET_CATEGORIES.map((c) => (
              <option key={c} value={c}>{humanize(c)}</option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="priority" className="text-sm font-medium text-slate-700">Priority</label>
          <select id="priority" name="priority" defaultValue="medium" className={inputClass}>
            {TICKET_PRIORITIES.map((p) => (
              <option key={p} value={p}>{humanize(p)}</option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="requester_email" className="text-sm font-medium text-slate-700">
            Requester email <span className="font-normal text-slate-400">(optional)</span>
          </label>
          <input
            id="requester_email"
            name="requester_email"
            type="email"
            maxLength={320}
            aria-invalid={Boolean(errors.requester_email)}
            aria-describedby={describedBy("requester_email")}
            className={inputClass}
          />
          <FieldError id="requester_email-error" message={errors.requester_email} />
        </div>
      </div>

      <div className="flex justify-end gap-2">
        <Button type="button" variant="secondary" onClick={() => router.back()}>
          Cancel
        </Button>
        <Button type="submit" disabled={submitting}>
          {submitting ? "Creating…" : "Create ticket"}
        </Button>
      </div>
    </form>
  );
}
