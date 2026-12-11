"use client";

/** Paid users (docs/plans/seats-plan.md): the company pays for N users; the Owner may add more,
 * up to the maximum Versync set, after agreeing to the cost shown here. The server decides and
 * refuses without the agreement; these screens only show what it says. */

import { useQuery } from "@tanstack/react-query";
import { Info } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api } from "@/lib/api/client";
import { ApiError, unwrap } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth";
import { formatMoney } from "@/lib/deals";

/** What the server sends when the Owner must agree first (409 seat_needs_confirmation). */
export type SeatQuestion = {
  detail: string;
  code: "seat_needs_confirmation" | "seat_price_changed";
  extra_users: number;
  paid_users: number;
  price_per_user_minor: number;
  currency: string;
  new_monthly_minor: number;
  next_bill_on: string | null;
};

export function seatQuestion(e: unknown): SeatQuestion | null {
  const body = e instanceof ApiError ? (e.body as Partial<SeatQuestion> | undefined) : undefined;
  if (body && (body.code === "seat_needs_confirmation" || body.code === "seat_price_changed")) return body as SeatQuestion;
  return null;
}

/** The body fields that say "I agree to this price". */
export function agree(q: SeatQuestion) {
  return { confirm_extra_cost: true, price_seen_minor: q.price_per_user_minor };
}

export function useSeats(enabled = true) {
  return useQuery({
    queryKey: ["users", "limit"],
    queryFn: async () => unwrap(await api.GET("/api/v1/users/limit")),
    enabled,
  });
}

export function billDate(iso: string | null | undefined): string {
  if (!iso) return "your next bill";
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

/** The agreement step: what it costs, from when, and the new monthly total. */
export function SeatConfirmDialog({
  question,
  who,
  busy,
  onConfirm,
  onCancel,
}: {
  question: SeatQuestion;
  who: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const each = formatMoney(question.price_per_user_minor, question.currency);
  const total = formatMoney(question.new_monthly_minor, question.currency);
  const n = question.extra_users;
  return (
    <Dialog open onOpenChange={(open) => !open && onCancel()}>
      <DialogContent data-testid="seat-confirm">
        <DialogHeader>
          <DialogTitle>{question.code === "seat_price_changed" ? "The price has changed" : "Add to your bill?"}</DialogTitle>
        </DialogHeader>
        <div className="space-y-3 text-sm">
          <p>
            You&apos;re using all {question.paid_users} paid users. Adding {who} adds{" "}
            <b>
              {each}/month{n > 1 ? ` × ${n}` : ""}
            </b>{" "}
            to your bill from <b>{billDate(question.next_bill_on)}</b>.
          </p>
          <p className="rounded-md bg-muted px-3 py-2">
            Your new monthly total: <b data-testid="seat-new-total">{total}</b>
          </p>
          <p className="text-xs text-muted-foreground">
            Your next bill counts the most users you had at any time this month. You can remove a user from your bill when you disable them.
          </p>
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" onClick={onCancel}>
            Cancel
          </Button>
          <Button type="button" disabled={busy} onClick={onConfirm}>
            Add and continue
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** "3 of 5 users · paying for 3 · ₹1,197/month · next bill 1 Jan 2027" */
export function SeatSummary() {
  const { can } = useAuth();
  const seats = useSeats(can("users.manage"));
  const s = seats.data;
  if (!s || (s.limit == null && s.paid_users == null)) return null;
  const parts = [s.limit != null ? `${s.used} of ${s.limit} users` : `${s.used} users`];
  if (s.paid_users != null) {
    parts.push(s.plan === "trial" ? "free during your trial" : `paying for ${s.paid_users}`);
    if (s.next_bill_minor != null) parts.push(`${formatMoney(s.next_bill_minor, s.currency)}/month`);
    if (s.next_bill_on) parts.push(`next bill ${billDate(s.next_bill_on)}`);
  }
  return (
    <span
      data-testid="seat-summary"
      className="whitespace-nowrap text-xs text-muted-foreground"
      title="Active users and pending invites. Your next bill counts the most paid users you had since your last payment."
    >
      {parts.join(" · ")}
    </span>
  );
}

/** For the Owner, in the last 7 days of a trial: what the plan will cost. */
export function TrialEndingBanner() {
  const { me } = useAuth();
  const owner = me?.role.key === "owner";
  const seats = useSeats(owner);
  const s = seats.data;
  if (!owner || !s || s.plan !== "trial" || s.paid_users == null || !s.trial_ends_on || s.next_bill_minor == null) return null;
  const days = Math.round((new Date(`${s.trial_ends_on}T00:00:00`).getTime() - new Date().setHours(0, 0, 0, 0)) / 86_400_000);
  if (days < 0 || days > 7) return null;
  return (
    <div data-testid="trial-banner" className="flex items-center gap-2 border-b bg-amber-50 px-4 py-2 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-100">
      <Info className="size-4 shrink-0" />
      <span className="flex-1">
        Your plan starts on <b>{billDate(s.next_bill_on)}</b> with {s.billed_users} users:{" "}
        <b>{formatMoney(s.next_bill_minor, s.currency)}/month</b>.
      </span>
      <Link href="/settings/users" className="underline">
        Users
      </Link>
    </div>
  );
}
