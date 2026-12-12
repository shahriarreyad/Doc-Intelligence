"use client";

import { useEffect, useState } from "react";
import { useFieldArray, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, Flag, Info, Plus, Save, Trash2, X } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Invoice } from "@/lib/types";
import { cn, FIELD_LABELS } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const money = z
  .string()
  .trim()
  .refine((v) => v === "" || /^-?[\d.,\s]+$/.test(v), "Enter a number");

export const invoiceSchema = z.object({
  invoice_number: z.string().trim().max(120),
  invoice_date: z.string().trim().refine((v) => v === "" || !Number.isNaN(Date.parse(v)), "Use YYYY-MM-DD"),
  supplier_name: z.string().trim().max(300),
  customer_name: z.string().trim().max(300),
  currency: z.string().trim().refine((v) => v === "" || /^[A-Za-z]{3}$/.test(v), "3-letter ISO code"),
  subtotal: money,
  discount: money,
  shipping: money,
  tax_rate: money,
  tax: money,
  total: money,
  line_items: z.array(
    z.object({
      position: z.number().nullable(),
      description: z.string(),
      quantity: money,
      unit_price: money,
      amount: money,
      deleted: z.boolean(),
    }),
  ),
  reason: z.string().max(2000),
});
export type InvoiceForm = z.infer<typeof invoiceSchema>;

const FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "currency", "subtotal", "discount", "shipping", "tax_rate", "tax", "total"] as const;

function toForm(inv: Invoice): InvoiceForm {
  return {
    invoice_number: inv.invoice_number ?? "",
    invoice_date: inv.invoice_date ?? "",
    supplier_name: inv.supplier_name ?? "",
    customer_name: inv.customer_name ?? "",
    currency: inv.currency ?? "",
    subtotal: inv.subtotal ?? "",
    discount: inv.discount ?? "",
    shipping: inv.shipping ?? "",
    tax_rate: inv.tax_rate ?? "",
    tax: inv.tax ?? "",
    total: inv.total ?? "",
    line_items: inv.line_items.map((li) => ({
      position: li.position, description: li.description ?? "", quantity: li.quantity ?? "", unit_price: li.unit_price ?? "",
      amount: li.amount ?? "", deleted: false,
    })),
    reason: "",
  };
}

/** Editable extraction result with evidence, confidence and review actions. Every save is audited server-side. */
export function InvoiceEditor({ documentId, invoice, onSaved }: { documentId: string; invoice: Invoice; onSaved?: () => void }) {
  const { canEdit } = useAuth();
  const qc = useQueryClient();
  const [message, setMessage] = useState<{ tone: "ok" | "err"; text: string } | null>(null);
  const form = useForm<InvoiceForm>({ resolver: zodResolver(invoiceSchema), defaultValues: toForm(invoice) });
  const { fields, append } = useFieldArray({ control: form.control, name: "line_items" });

  useEffect(() => form.reset(toForm(invoice)), [invoice, form]);

  const mutation = useMutation({
    mutationFn: (body: Parameters<typeof api.correct>[1]) => api.correct(documentId, body),
    onSuccess: (res, body) => {
      qc.setQueryData(["result", documentId], res);
      qc.invalidateQueries({ queryKey: ["documents"] });
      qc.invalidateQueries({ queryKey: ["review"] });
      qc.invalidateQueries({ queryKey: ["history", documentId] });
      setMessage({ tone: "ok", text: body.action ? `Record ${body.action === "approve" ? "approved" : body.action === "reject" ? "rejected" : "flagged"}` : "Corrections saved and re-validated" });
      onSaved?.();
    },
    onError: (e) => setMessage({ tone: "err", text: e instanceof ApiError ? e.message : "Save failed" }),
  });

  const buildBody = (values: InvoiceForm) => {
    const original = toForm(invoice);
    const changed: Record<string, string | null> = {};
    FIELDS.forEach((f) => {
      if (values[f] !== original[f]) changed[f] = values[f] === "" ? null : values[f];
    });
    const line_items: Record<string, unknown>[] = [];
    values.line_items.forEach((li, i) => {
      const orig = original.line_items[i];
      if (li.deleted && li.position !== null) {
        line_items.push({ position: li.position, delete: true });
        return;
      }
      if (li.deleted) return;
      const patch: Record<string, unknown> = {};
      (["description", "quantity", "unit_price", "amount"] as const).forEach((k) => {
        if (!orig || li[k] !== orig[k]) patch[k] = li[k] === "" ? null : li[k];
      });
      if (Object.keys(patch).length) line_items.push({ ...(li.position !== null ? { position: li.position } : {}), ...patch });
    });
    return { invoice_id: invoice.id, fields: changed, line_items: line_items.length ? line_items : undefined, reason: values.reason || undefined };
  };

  const onSave = form.handleSubmit((values) => {
    const body = buildBody(values);
    if (!Object.keys(body.fields).length && !body.line_items) {
      setMessage({ tone: "ok", text: "No changes to save" });
      return;
    }
    mutation.mutate(body);
  });

  const act = (action: "approve" | "reject" | "flag") =>
    form.handleSubmit((values) => mutation.mutate({ ...buildBody(values), action }))();

  const ungrounded = new Set(invoice.quality?.ungrounded_fields ?? []);
  const ambiguous = new Set(invoice.quality?.ambiguous_fields ?? []);
  const verified = new Set(invoice.quality?.human_verified_fields ?? []);
  const disabled = !canEdit || mutation.isPending;

  return (
    <form onSubmit={onSave} className="space-y-5" aria-label="Extracted invoice fields">
      <div className="grid gap-3 sm:grid-cols-2">
        {FIELDS.map((f) => {
          const ev = invoice.field_evidence?.[f];
          const conf = invoice.field_confidence?.[f];
          const err = form.formState.errors[f]?.message;
          return (
            <div key={f} className={cn("rounded-md border bg-card p-2.5", ungrounded.has(f) && !verified.has(f) && "border-amber-500/50 bg-amber-50/40")}>
              <div className="flex items-center justify-between gap-2">
                <Label htmlFor={`f-${f}`}>{FIELD_LABELS[f]}</Label>
                <span className="flex items-center gap-1 text-[10px] text-muted-foreground">
                  {verified.has(f) ? <span className="font-semibold text-forest-600">human verified</span> : null}
                  {ungrounded.has(f) && !verified.has(f) ? <span className="flex items-center gap-0.5 font-semibold text-amber-600"><AlertTriangle className="h-3 w-3" />not in source</span> : null}
                  {ambiguous.has(f) ? <span className="font-semibold text-amber-600">ambiguous</span> : null}
                  {conf !== undefined ? <span className="tabular">{Math.round(conf * 100)}%</span> : null}
                </span>
              </div>
              <Input id={`f-${f}`} {...form.register(f)} disabled={disabled} className="mt-1 h-8" placeholder="not found" aria-invalid={!!err} />
              {err ? <p className="mt-1 text-[11px] text-danger-600">{err}</p> : null}
              {ev?.text ? (
                <p className="mt-1 truncate text-[11px] text-muted-foreground" title={ev.text}>
                  <Info className="mr-1 inline h-3 w-3" />
                  {ev.page ? `p.${ev.page}: ` : ""}&ldquo;{ev.text}&rdquo;
                </p>
              ) : null}
            </div>
          );
        })}
      </div>

      <div>
        <div className="mb-2 flex items-center justify-between">
          <h4 className="text-sm font-semibold text-navy-900">Line items</h4>
          {canEdit ? (
            <Button type="button" size="sm" variant="outline" onClick={() => append({ position: null, description: "", quantity: "", unit_price: "", amount: "", deleted: false })}>
              <Plus /> Add line
            </Button>
          ) : null}
        </div>
        <div className="overflow-x-auto rounded-md border">
          <table className="w-full text-xs">
            <thead className="bg-muted/60 text-left text-[10px] uppercase tracking-wide text-muted-foreground">
              <tr>
                <th className="px-2 py-2">#</th><th className="px-2">Description</th><th className="px-2 text-right">Qty</th>
                <th className="px-2 text-right">Unit price</th><th className="px-2 text-right">Amount</th><th className="w-8" />
              </tr>
            </thead>
            <tbody className="divide-y">
              {fields.length === 0 ? (
                <tr><td colSpan={6} className="px-2 py-4 text-center text-muted-foreground">No line items extracted</td></tr>
              ) : null}
              {fields.map((row, i) => {
                const deleted = form.watch(`line_items.${i}.deleted`);
                return (
                  <tr key={row.id} className={cn(deleted && "opacity-40 line-through")}>
                    <td className="px-2 text-muted-foreground">{row.position ?? "new"}</td>
                    <td className="px-1 py-1"><Input aria-label={`Line ${i + 1} description`} {...form.register(`line_items.${i}.description`)} disabled={disabled || deleted} className="h-7 text-xs" /></td>
                    <td className="w-20 px-1"><Input aria-label={`Line ${i + 1} quantity`} {...form.register(`line_items.${i}.quantity`)} disabled={disabled || deleted} className="h-7 text-right text-xs" /></td>
                    <td className="w-28 px-1"><Input aria-label={`Line ${i + 1} unit price`} {...form.register(`line_items.${i}.unit_price`)} disabled={disabled || deleted} className="h-7 text-right text-xs" /></td>
                    <td className="w-28 px-1"><Input aria-label={`Line ${i + 1} amount`} {...form.register(`line_items.${i}.amount`)} disabled={disabled || deleted} className="h-7 text-right text-xs" /></td>
                    <td className="px-1">
                      {canEdit ? (
                        <button type="button" aria-label={`Remove line ${i + 1}`} onClick={() => form.setValue(`line_items.${i}.deleted`, !deleted, { shouldDirty: true })} className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-danger-600">
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      ) : null}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {canEdit ? (
        <div className="space-y-3 rounded-md border bg-muted/30 p-3">
          <div>
            <Label htmlFor="reason">Reason / note (stored in the audit trail)</Label>
            <Textarea id="reason" {...form.register("reason")} className="mt-1" rows={2} placeholder="e.g. corrected OCR misread of total" />
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={disabled}><Save /> Save corrections</Button>
            <Button type="button" variant="secondary" disabled={disabled} onClick={() => act("approve")}><Check /> Approve</Button>
            <Button type="button" variant="outline" disabled={disabled} onClick={() => act("flag")}><Flag /> Mark for review</Button>
            <Button type="button" variant="destructive" disabled={disabled} onClick={() => act("reject")}><X /> Reject</Button>
          </div>
        </div>
      ) : (
        <p className="text-xs text-muted-foreground">Your role is read-only; ask an admin for reviewer access to edit.</p>
      )}
      {message ? (
        <p role="status" className={cn("text-xs font-medium", message.tone === "ok" ? "text-forest-600" : "text-danger-600")}>{message.text}</p>
      ) : null}
    </form>
  );
}
