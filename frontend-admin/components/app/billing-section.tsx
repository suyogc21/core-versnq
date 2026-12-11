"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { NativeSelect } from "@/components/app/native-select";
import { money, PlanBadge } from "@/components/app/plan-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";

type Company = {
  id: string;
  plan: string;
  trial_ends_on?: string | null;
  paid_until?: string | null;
  price_per_user_minor?: number | null;
  currency: string;
  billing_state: string;
  days_left?: number | null;
};

const METHODS = [
  ["upi", "UPI"],
  ["bank", "Bank transfer"],
  ["card", "Card"],
  ["cash", "Cash"],
  ["other", "Other"],
] as const;

function isoToday(): string {
  return new Date(Date.now() + 5.5 * 3600_000).toISOString().slice(0, 10); // India date
}

function monthAfter(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCMonth(d.getUTCMonth() + 1);
  return d.toISOString().slice(0, 10);
}

/** Versync's own billing of the company (Suyog, Dec 11): plan, trial end, paid-until, price
 * per user, and the payments it made. Kept by staff: nothing is charged or switched off. */
export function BillingSection({ t, users, onSaved }: { t: Company; users: number | null; onSaved: () => Promise<unknown> }) {
  const queryClient = useQueryClient();
  const path = { params: { path: { tenant_id: t.id } } };
  const payments = useQuery({
    queryKey: ["tenant-payments", t.id],
    queryFn: async () => unwrap(await api.GET("/platform/tenants/{tenant_id}/payments", path)),
  });
  const [plan, setPlan] = useState(t.plan);
  const [trialEnds, setTrialEnds] = useState(t.trial_ends_on ?? "");
  const [paidUntil, setPaidUntil] = useState(t.paid_until ?? "");
  const [price, setPrice] = useState(t.price_per_user_minor != null ? String(t.price_per_user_minor / 100) : "");
  const monthly = t.price_per_user_minor != null && users != null ? t.price_per_user_minor * users : null;

  const start = t.paid_until && t.paid_until >= isoToday() ? t.paid_until : isoToday();
  const [paidOn, setPaidOn] = useState(isoToday());
  const [amount, setAmount] = useState(monthly != null ? String(monthly / 100) : "");
  const [method, setMethod] = useState("upi");
  const [covers, setCovers] = useState(monthAfter(start));
  const [note, setNote] = useState("");

  async function saveBilling(e: React.FormEvent) {
    e.preventDefault();
    const rupees = price.trim() === "" ? null : Number(price);
    if (rupees !== null && !(rupees >= 0)) return toast.error("Type the price per user in rupees, or leave it empty.");
    try {
      unwrap(
        await api.PUT("/platform/tenants/{tenant_id}/billing", {
          ...path,
          body: {
            plan: plan as "trial" | "paid",
            trial_ends_on: trialEnds || null,
            paid_until: paidUntil || null,
            price_per_user_minor: rupees === null ? null : Math.round(rupees * 100),
          },
        }),
      );
      await onSaved();
      toast.success("Plan saved.");
    } catch (err) {
      toast.error((err as Error).message);
    }
  }

  async function recordPayment(e: React.FormEvent) {
    e.preventDefault();
    const rupees = Number(amount);
    if (!(rupees > 0)) return toast.error("Type the amount received in rupees.");
    try {
      unwrap(
        await api.POST("/platform/tenants/{tenant_id}/payments", {
          ...path,
          body: {
            paid_on: paidOn,
            amount_minor: Math.round(rupees * 100),
            method: method as (typeof METHODS)[number][0],
            covers_until: covers,
            note: note.trim() || null,
          },
        }),
      );
      setNote("");
      await Promise.all([onSaved(), queryClient.invalidateQueries({ queryKey: ["tenant-payments", t.id] })]);
      toast.success(`Payment recorded. Paid until ${new Date(covers).toLocaleDateString()}.`);
    } catch (err) {
      toast.error((err as Error).message);
    }
  }

  return (
    <section className="space-y-3" aria-label="Billing">
      <div className="flex items-center gap-2">
        <h2 className="font-semibold">Billing</h2>
        <PlanBadge t={t} />
      </div>
      {monthly != null && (
        <p data-monthly>
          {users} users × {money(t.price_per_user_minor as number, t.currency)} = <b>{money(monthly, t.currency)}</b> a month
        </p>
      )}

      <form onSubmit={saveBilling} className="grid max-w-2xl grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="space-y-1.5">
          <Label htmlFor="plan">Plan</Label>
          <NativeSelect id="plan" value={plan} onChange={(e) => setPlan(e.target.value)}>
            <option value="trial">Trial</option>
            <option value="paid">Paid</option>
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="trial_ends_on">Trial ends</Label>
          <Input id="trial_ends_on" type="date" value={trialEnds} onChange={(e) => setTrialEnds(e.target.value)} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="paid_until">Paid until</Label>
          <Input id="paid_until" type="date" value={paidUntil} onChange={(e) => setPaidUntil(e.target.value)} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="price">Price per user (₹/month)</Label>
          <Input id="price" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} />
        </div>
        <div className="col-span-full">
          <Button type="submit" variant="outline">
            Save plan
          </Button>
        </div>
      </form>

      <h3 className="pt-2 font-medium">Payments</h3>
      <form onSubmit={recordPayment} className="grid max-w-2xl grid-cols-2 gap-3 sm:grid-cols-4" aria-label="Record a payment">
        <div className="space-y-1.5">
          <Label htmlFor="paid_on">Received on</Label>
          <Input id="paid_on" type="date" value={paidOn} onChange={(e) => setPaidOn(e.target.value)} required />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="amount">Amount (₹)</Label>
          <Input id="amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} required />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="method">How</Label>
          <NativeSelect id="method" value={method} onChange={(e) => setMethod(e.target.value)}>
            {METHODS.map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="covers_until">Pays until</Label>
          <Input id="covers_until" type="date" value={covers} onChange={(e) => setCovers(e.target.value)} required />
        </div>
        <Input aria-label="Note" placeholder="Note (optional), e.g. 5 users, December" className="col-span-full" value={note} onChange={(e) => setNote(e.target.value)} />
        <div className="col-span-full">
          <Button type="submit">Record payment</Button>
        </div>
      </form>

      {(payments.data ?? []).length > 0 ? (
        <table className="w-full max-w-2xl text-sm">
          <thead className="text-left text-xs text-muted-foreground">
            <tr>
              <th className="py-1">Received</th>
              <th>Amount</th>
              <th>How</th>
              <th>Pays until</th>
              <th>Note</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {(payments.data ?? []).map((p) => (
              <tr key={p.id}>
                <td className="py-1.5">{new Date(p.paid_on).toLocaleDateString()}</td>
                <td>{money(p.amount_minor, p.currency)}</td>
                <td>{METHODS.find(([k]) => k === p.method)?.[1] ?? p.method}</td>
                <td>{new Date(p.covers_until).toLocaleDateString()}</td>
                <td className="text-muted-foreground">{p.note}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="text-xs text-muted-foreground">No payments recorded yet.</p>
      )}
      <p className="text-xs text-muted-foreground">
        Kept by you: nothing is charged or switched off automatically. Every morning you get an email listing trials ending within 3 days and payments running out.
      </p>
    </section>
  );
}
