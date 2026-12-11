"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { money } from "@/components/app/plan-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema";

export type Seats = components["schemas"]["SeatsOut"];

const ACTION: Record<string, string> = {
  "seats.added": "Added (Owner agreed)",
  "seats.removed": "Removed from the bill",
  "seats.staff_changed": "Changed by Versync",
};

function count(text: string): number | null | "bad" {
  const t = text.trim();
  if (t === "") return null;
  const n = Number(t);
  return Number.isInteger(n) && n >= 1 ? n : "bad";
}

/** Paid users and the maximum (docs/plans/seats-plan.md). Paid users empty = the company isn't
 * on paid users: only the maximum applies, as before. */
export function SeatsSection({ tenantId, seats, currency, onSaved }: { tenantId: string; seats: Seats | undefined; currency: string; onSaved: () => Promise<unknown> }) {
  const queryClient = useQueryClient();
  const [paid, setPaid] = useState<string | null>(null);
  const [max, setMax] = useState<string | null>(null);
  const paidText = paid ?? seats?.paid_users?.toString() ?? "";
  const maxText = max ?? seats?.user_limit?.toString() ?? "";

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const p = count(paidText);
    const m = count(maxText);
    if (p === "bad" || m === "bad") return toast.error("Type whole numbers of users, or leave a box empty.");
    if (p !== null && m !== null && m < p) return toast.error("The maximum can't be below paid users.");
    try {
      const data = unwrap(
        await api.PUT("/platform/tenants/{tenant_id}/seats", { params: { path: { tenant_id: tenantId } }, body: { paid_users: p, user_limit: m } }),
      );
      queryClient.setQueryData(["tenant-seats", tenantId], data);
      setPaid(null);
      setMax(null);
      await onSaved();
      toast.success("Users saved.");
    } catch (err) {
      toast.error((err as Error).message);
    }
  }

  return (
    <section className="space-y-2" aria-label="Users">
      <h2 className="font-semibold">Users</h2>
      <form className="flex max-w-2xl flex-wrap items-end gap-3" onSubmit={save}>
        <div className="space-y-1.5">
          <Label htmlFor="paid_users">Paid users</Label>
          <Input
            id="paid_users"
            inputMode="numeric"
            placeholder="Off"
            className="w-28"
            value={paidText}
            onChange={(e) => {
              setPaid(e.target.value);
              // the maximum starts equal to paid users (Suyog, Dec 11)
              if (maxText === "" || maxText === paidText) setMax(e.target.value);
            }}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="user_limit">Maximum users</Label>
          <Input id="user_limit" inputMode="numeric" placeholder="No limit" className="w-28" value={maxText} onChange={(e) => setMax(e.target.value)} />
        </div>
        <Button type="submit" variant="outline" disabled={paid === null && max === null}>
          Save
        </Button>
        {seats && (
          <span className="pb-2 text-muted-foreground" data-seats>
            {seats.used} in use
            {seats.billed_users != null && <> · next bill counts {seats.billed_users}</>}
            {seats.next_bill_minor != null && (
              <>
                {" "}
                · <b>{money(seats.next_bill_minor, currency)}</b>
                {seats.next_bill_on && <> on {new Date(seats.next_bill_on).toLocaleDateString()}</>}
              </>
            )}
          </span>
        )}
      </form>
      <p className="text-xs text-muted-foreground">
        Paid users: what the company pays for. Up to the maximum, its Owner can add users after agreeing to the extra cost; at the maximum they must ask you. Empty paid
        users = off (only the maximum applies). The next bill counts the most paid users since the last payment; saving paid users here starts that count again.
      </p>
      {seats && seats.history.length > 0 && (
        <table className="w-full max-w-2xl text-sm" aria-label="Paid users history">
          <thead className="text-left text-xs text-muted-foreground">
            <tr>
              <th className="py-1">When</th>
              <th>What</th>
              <th>Paid users</th>
              <th>Price</th>
              <th>By</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {seats.history.map((h, i) => (
              <tr key={i}>
                <td className="py-1.5">{new Date(h.at).toLocaleString()}</td>
                <td>{ACTION[h.action] ?? h.action}</td>
                <td>
                  {h.before ?? "off"} → {h.after ?? "off"}
                </td>
                <td>{h.price_per_user_minor != null ? money(h.price_per_user_minor, currency) : "—"}</td>
                <td className="text-muted-foreground">{h.by ?? "Versync"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
