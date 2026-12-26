"use client";

import { useState, type FormEvent } from "react";
import type { RequestOut } from "@/lib/types";
import { Button, ErrorNote, Field, control } from "./ui";

const NUMBERS = [
  ["quantity", "Quantity", 500],
  ["min_ram_gb", "Minimum RAM (GB)", 16],
  ["min_storage_gb", "Minimum storage (GB)", 512],
  ["min_warranty_months", "Minimum warranty (months)", 36],
] as const;

const WEIGHTS = [
  ["price", "Price", "0.60"],
  ["delivery", "Delivery", "0.20"],
  ["warranty", "Warranty", "0.10"],
  ["payment", "Payment terms", "0.10"],
] as const;

export function RequestForm({
  initial,
  submitLabel,
  onSubmit,
}: {
  initial?: RequestOut;
  submitLabel: string;
  onSubmit: (body: object) => Promise<void>;
}) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "").trim();
    const body = {
      title: text("title"),
      ...Object.fromEntries(NUMBERS.map(([name]) => [name, Number(text(name))])),
      budget_per_unit: text("budget_per_unit"),
      currency: text("currency"),
      max_delivery_days: text("max_delivery_days") ? Number(text("max_delivery_days")) : null,
      weights: Object.fromEntries(WEIGHTS.map(([name]) => [name, text(`weight_${name}`)])),
    };
    setBusy(true);
    setError(null);
    try {
      await onSubmit(body);
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="Title" name="title" required defaultValue={initial?.title} />
      <div className="grid gap-3 sm:grid-cols-2">
        {NUMBERS.map(([name, label, fallback]) => (
          <Field key={name} label={label} name={name} type="number" min={0} required
            defaultValue={initial?.[name] ?? fallback} />
        ))}
        <Field label="Budget per unit" name="budget_per_unit" type="number" step="0.01" min={0} required
          defaultValue={initial?.budget_per_unit ?? "600"} />
        <label className="block text-sm">
          <span className="mb-1 block font-medium">Currency</span>
          <select name="currency" className={control} defaultValue={initial?.currency ?? "USD"}>
            {["USD", "EUR", "GBP"].map((code) => (
              <option key={code}>{code}</option>
            ))}
          </select>
        </label>
        <Field label="Longest delivery in days (optional)" name="max_delivery_days" type="number" min={1}
          defaultValue={initial?.max_delivery_days ?? ""} />
      </div>
      <fieldset className="grid gap-3 sm:grid-cols-4">
        <legend className="mb-1 text-sm font-medium">Ranking weights (must add up to 1)</legend>
        {WEIGHTS.map(([name, label, fallback]) => (
          <Field key={name} label={label} name={`weight_${name}`} type="number" step="0.01" min={0} max={1}
            required defaultValue={initial?.weights[name] ?? fallback} />
        ))}
      </fieldset>
      <ErrorNote error={error} />
      <Button type="submit" disabled={busy}>
        {submitLabel}
      </Button>
    </form>
  );
}
