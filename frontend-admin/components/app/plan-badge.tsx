import { Badge } from "@/components/ui/badge";

/** Versync's own billing of a company (Dec 11): trial / trial ended / paid / overdue. */
export function PlanBadge({ t }: { t: { billing_state?: string; days_left?: number | null } }) {
  const d = t.days_left;
  const label =
    t.billing_state === "trial"
      ? d == null ? "Trial" : `Trial: ${d} day${d === 1 ? "" : "s"} left`
      : t.billing_state === "trial_ended"
        ? "Trial ended"
        : t.billing_state === "overdue"
          ? "Payment overdue"
          : d != null && d <= 3 ? `Paid: ${d} day${d === 1 ? "" : "s"} left` : "Paid";
  const tone =
    t.billing_state === "trial_ended" || t.billing_state === "overdue"
      ? "border-red-500/50 bg-red-500/10 text-red-700 dark:text-red-300"
      : (d != null && d <= 3) ? "border-amber-500/50 bg-amber-500/10 text-amber-800 dark:text-amber-300" : "";
  return (
    <Badge variant="outline" data-plan={t.billing_state} className={`whitespace-nowrap ${tone}`}>
      {label}
    </Badge>
  );
}

/** "₹1,995" from minor units. */
export function money(minor: number, currency = "INR") {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency, minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(minor / 100);
}
