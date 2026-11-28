"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Copy, Download, FileText, Mail, Plus, Send, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/app/app-shell";
import { NativeSelect } from "@/components/app/native-select";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema";
import { useAuth } from "@/lib/auth";
import { formatMoney, moneyInput, parseMoney } from "@/lib/deals";
import { day, useTaxRates } from "@/lib/money";
import { QUOTE_STATUS, openQuotePdf, useQuote } from "@/lib/quotes";

type Quote = components["schemas"]["QuoteDetail"];
type LineDraft = { description: string; quantity: string; unit: string; discount: string; tax_rate_id: string; product_id: string | null };

async function run<T>(work: () => Promise<T>, done?: string): Promise<T | undefined> {
  try {
    const out = await work();
    if (done) toast.success(done);
    return out;
  } catch (e) {
    toast.error((e as Error).message);
    return undefined;
  }
}

/** A quotation (CR-03): edited while a draft; then sent, answered and turned into an invoice. */
export default function QuotePage() {
  const { id } = useParams<{ id: string }>();
  const quote = useQuote(id);
  const q = quote.data;
  if (quote.isLoading) return <p className="p-6 text-muted-foreground">Loading…</p>;
  if (!q)
    return (
      <>
        <PageHeader back={{ href: "/money?tab=quotes", label: "Quotes" }} title="Not found" />
        <p className="p-8 text-center text-muted-foreground">This quote doesn&apos;t exist or you don&apos;t have access to it.</p>
      </>
    );
  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-auto">
      <PageHeader
        back={q.deal_id ? { href: `/deals/${q.deal_id}`, label: "Deal" } : { href: "/money?tab=quotes", label: "Quotes" }}
        title={q.number ?? "Draft quote"}
        actions={<span className="rounded-full bg-muted px-2.5 py-0.5 text-xs font-medium" data-quote-status={q.status}>{QUOTE_STATUS[q.status] ?? q.status}</span>}
      />
      <div className="px-4 pt-3 text-[13px] text-muted-foreground md:px-6">
        For{" "}
        <Link href={`/leads/${q.lead_id}`} className="font-medium text-foreground hover:underline">
          {q.lead_name}
        </Link>{" "}
        · {q.currency}
        {q.issue_date && ` · sent ${day(q.issue_date)}`}
        {q.valid_until && ` · valid until ${day(q.valid_until)}`}
      </div>
      <Body key={q.version} q={q} />
    </div>
  );
}

function toDraft(q: Quote): LineDraft[] {
  return q.lines.map((l) => ({
    description: l.description,
    quantity: String(l.quantity),
    unit: moneyInput(l.unit_price_minor, q.currency),
    discount: l.discount_minor ? moneyInput(l.discount_minor, q.currency) : "",
    tax_rate_id: l.tax_rate_id ?? "",
    product_id: l.product_id ?? null,
  }));
}

function Body({ q }: { q: Quote }) {
  const { can } = useAuth();
  const router = useRouter();
  const qc = useQueryClient();
  const rates = useTaxRates();
  const draft = q.status === "draft";
  const editable = draft && can("quotes.create");
  const [lines, setLines] = useState<LineDraft[]>(() => toDraft(q));
  const [notes, setNotes] = useState(q.notes ?? "");
  const [valid, setValid] = useState(q.valid_until ?? "");
  const [note, setNote] = useState("");
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["quote", q.id] });
    qc.invalidateQueries({ queryKey: ["quotes"] });
  };
  const set = (i: number, patch: Partial<LineDraft>) => setLines(lines.map((l, n) => (n === i ? { ...l, ...patch } : l)));
  const defaultRate = rates.data?.find((r) => r.is_active)?.id ?? "";

  async function save() {
    const out = [];
    for (const [i, l] of lines.entries()) {
      const unit = parseMoney(l.unit, q.currency);
      const discount = parseMoney(l.discount || "0", q.currency);
      const qty = Number(l.quantity);
      if (!l.description.trim()) throw new Error(`Line ${i + 1} needs a description`);
      if (unit === null || discount === null || !Number.isInteger(qty) || qty < 1) throw new Error(`Check the numbers on line ${i + 1}`);
      out.push({ description: l.description.trim(), quantity: qty, unit_price_minor: unit, discount_minor: discount, tax_rate_id: l.tax_rate_id || null, product_id: l.product_id });
    }
    unwrap(await api.PATCH("/api/v1/quotes/{quote_id}", { params: { path: { quote_id: q.id } }, body: { version: q.version, lines: out, notes, valid_until: valid || null } }));
    refresh();
  }
  async function send(email: boolean) {
    if (draft) await save();
    unwrap(await api.POST("/api/v1/quotes/{quote_id}/send", { params: { path: { quote_id: q.id } }, body: { email } }));
    refresh();
  }
  async function answer(accepted: boolean) {
    unwrap(await api.POST("/api/v1/quotes/{quote_id}/answer", { params: { path: { quote_id: q.id } }, body: { accepted, note: note || null } }));
    refresh();
  }

  return (
    <div className="grid items-start gap-4 p-4 md:px-6 lg:grid-cols-[minmax(0,1fr)_320px]">
      <section className="surface space-y-3 p-4">
        <h4 className="text-[13px] font-semibold">Lines</h4>
        {editable ? (
          <>
            {lines.map((l, i) => (
              <div key={i} className="grid grid-cols-2 gap-2 rounded-lg border p-2 sm:grid-cols-[minmax(0,1fr)_64px_110px_100px_130px_32px]" data-line={i}>
                <Input aria-label="Description" className="col-span-2 sm:col-span-1" value={l.description} onChange={(e) => set(i, { description: e.target.value })} placeholder="What is it for" />
                <Input aria-label="Quantity" inputMode="numeric" value={l.quantity} onChange={(e) => set(i, { quantity: e.target.value })} />
                <Input aria-label="Unit price" inputMode="decimal" value={l.unit} onChange={(e) => set(i, { unit: e.target.value })} placeholder="Price" />
                <Input aria-label="Discount" inputMode="decimal" value={l.discount} onChange={(e) => set(i, { discount: e.target.value })} placeholder="Discount" />
                <NativeSelect aria-label="Tax" value={l.tax_rate_id} onChange={(e) => set(i, { tax_rate_id: e.target.value })}>
                  <option value="">No tax</option>
                  {(rates.data ?? [])
                    .filter((r) => r.is_active || r.id === l.tax_rate_id)
                    .map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name}
                      </option>
                    ))}
                </NativeSelect>
                <Button size="icon" variant="ghost" aria-label="Remove line" onClick={() => setLines(lines.filter((_, n) => n !== i))}>
                  <Trash2 />
                </Button>
              </div>
            ))}
            <Button size="sm" variant="outline" onClick={() => setLines([...lines, { description: "", quantity: "1", unit: "", discount: "", tax_rate_id: defaultRate, product_id: null }])}>
              <Plus /> Add line
            </Button>
          </>
        ) : (
          <ul className="divide-y text-sm">
            {q.lines.map((l) => (
              <li key={l.id} className="flex justify-between gap-3 py-1.5">
                <span>
                  {l.description} × {l.quantity}
                  {l.tax_name && <span className="text-xs text-muted-foreground"> · {l.tax_name}</span>}
                </span>
                <span className="tabular-nums">{formatMoney(l.total_minor, q.currency)}</span>
              </li>
            ))}
          </ul>
        )}
        <dl className="space-y-1 border-t pt-2 text-sm">
          <div className="flex justify-between">
            <dt className="text-muted-foreground">Subtotal</dt>
            <dd className="tabular-nums">{formatMoney(q.subtotal_minor, q.currency)}</dd>
          </div>
          {q.tax_minor > 0 && (
            <div className="flex justify-between">
              <dt className="text-muted-foreground">Tax</dt>
              <dd className="tabular-nums">{formatMoney(q.tax_minor, q.currency)}</dd>
            </div>
          )}
          <div className="flex justify-between font-semibold">
            <dt>Total</dt>
            <dd className="tabular-nums" data-quote-total>
              {formatMoney(q.total_minor, q.currency)}
            </dd>
          </div>
        </dl>
        {editable && <p className="text-[11px] text-muted-foreground">Totals update when you save.</p>}
      </section>

      <div className="space-y-4">
        <section className="surface space-y-3 p-4 text-sm">
          <div className="space-y-1">
            <Label className="text-xs">Valid until</Label>
            <Input type="date" value={valid} disabled={!editable} onChange={(e) => setValid(e.target.value)} />
          </div>
          <div className="space-y-1">
            <Label className="text-xs">Notes on the quote</Label>
            <Textarea rows={3} value={notes} disabled={!editable} onChange={(e) => setNotes(e.target.value)} />
          </div>
          {editable && (
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" onClick={() => run(save, "Saved")}>
                Save
              </Button>
              <Button size="sm" onClick={() => run(() => send(false), "Quote sent")}>
                <Send /> Mark as sent
              </Button>
              <Button size="sm" variant="outline" onClick={() => run(() => send(true), "Quote emailed")}>
                <Mail /> Send by email
              </Button>
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="ghost" onClick={() => run(() => openQuotePdf(q.id))}>
              <FileText /> PDF
            </Button>
            <Button size="sm" variant="ghost" onClick={() => run(() => openQuotePdf(q.id, true))}>
              <Download /> Download
            </Button>
            {q.status === "sent" && can("quotes.create") && (
              <Button size="sm" variant="ghost" onClick={() => run(() => send(true), "Quote emailed")}>
                <Mail /> Email again
              </Button>
            )}
          </div>
        </section>

        {(q.status === "sent" || q.status === "expired") && can("quotes.create") && (
          <section className="surface space-y-2 p-4 text-sm">
            <h4 className="text-[13px] font-semibold">The customer&apos;s answer</h4>
            <Input placeholder="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} />
            <div className="flex gap-2">
              <Button size="sm" onClick={() => run(() => answer(true), "Marked accepted")}>
                Accepted
              </Button>
              <Button size="sm" variant="outline" onClick={() => run(() => answer(false), "Marked declined")}>
                Declined
              </Button>
            </div>
          </section>
        )}

        {q.status === "accepted" && can("invoices.create") && (
          <section className="surface space-y-2 p-4 text-sm">
            <p>Accepted{q.answer_note ? `: ${q.answer_note}` : ""}.</p>
            <Button
              size="sm"
              onClick={() =>
                run(async () => {
                  const out = unwrap(await api.POST("/api/v1/quotes/{quote_id}/invoice", { params: { path: { quote_id: q.id } } }));
                  refresh();
                  if (out.invoice_id) router.push(`/invoices/${out.invoice_id}`);
                }, "Draft invoice made")
              }
            >
              Make invoice
            </Button>
          </section>
        )}
        {q.status === "invoiced" && q.invoice_id && (
          <section className="surface p-4 text-sm">
            Invoiced:{" "}
            <Link href={`/invoices/${q.invoice_id}`} className="font-medium hover:underline">
              open the invoice
            </Link>
          </section>
        )}

        <div className="flex flex-wrap gap-2">
          {can("quotes.create") && !draft && (
            <Button
              size="sm"
              variant="ghost"
              onClick={() =>
                run(async () => {
                  const out = unwrap(await api.POST("/api/v1/quotes/{quote_id}/copy", { params: { path: { quote_id: q.id } } }));
                  router.push(`/quotes/${out.id}`);
                }, "Copied into a new draft")
              }
            >
              <Copy /> Copy into a new quote
            </Button>
          )}
          {editable && (
            <Button
              size="sm"
              variant="ghost"
              className="text-muted-foreground hover:text-destructive"
              onClick={() =>
                confirm("Delete this draft quote?") &&
                run(async () => {
                  unwrap(await api.DELETE("/api/v1/quotes/{quote_id}", { params: { path: { quote_id: q.id } } }));
                  router.push(q.deal_id ? `/deals/${q.deal_id}` : "/money?tab=quotes");
                }, "Deleted")
              }
            >
              <Trash2 /> Delete draft
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
