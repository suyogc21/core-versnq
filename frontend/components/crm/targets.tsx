"use client";

/** CR-10: sales and activity targets. The table managers fill in (Settings → Targets) and the
 * progress bars on the dashboards. */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";
import { formatMoney, moneyInput, parseMoney } from "@/lib/deals";
import { cn } from "@/lib/utils";

export const METRIC_LABEL: Record<string, string> = {
  calls: "Calls a day",
  follow_ups: "Follow-ups a day",
  deals_won: "Deals won a month",
  booked: "Booked a month",
  collected: "Collected a month",
};
const SHORT: Record<string, string> = { calls: "calls", follow_ups: "follow-ups", deals_won: "deals", booked: "booked", collected: "collected" };
const MONEY = new Set(["booked", "collected"]);
const ORDER = ["calls", "follow_ups", "deals_won", "booked", "collected"];

export function TargetsTable() {
  const qc = useQueryClient();
  const data = useQuery({ queryKey: ["targets"], queryFn: async () => unwrap(await api.GET("/api/v1/targets")) });
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  if (!data.data) return <p className="text-muted-foreground">{data.isError ? data.error.message : "Loading…"}</p>;
  const d = data.data;
  const cur = d.base_currency;
  const key = (u: string, m: string) => `${u}:${m}`;
  const shown = (u: string, m: string, v: number | null | undefined) =>
    edits[key(u, m)] ?? (v == null ? "" : MONEY.has(m) ? moneyInput(v, cur) : String(v));
  const editable = d.people.filter((p) => p.editable);

  async function save() {
    const items: { user_id: string; metric: "calls" | "follow_ups" | "deals_won" | "booked" | "collected"; value: number | null }[] = [];
    for (const [k, text] of Object.entries(edits)) {
      const [user_id, metric] = k.split(":");
      const t = text.trim();
      let value: number | null = null;
      if (t) {
        value = MONEY.has(metric) ? parseMoney(t, cur) : Number.parseInt(t, 10);
        if (value == null || Number.isNaN(value) || value < 0) return toast.error(`Check the number for ${METRIC_LABEL[metric]}`);
      }
      items.push({ user_id, metric: metric as (typeof items)[number]["metric"], value });
    }
    if (!items.length) return;
    setBusy(true);
    try {
      unwrap(await api.PUT("/api/v1/targets", { body: { items } }));
      setEdits({});
      await qc.invalidateQueries({ queryKey: ["targets"] });
      await qc.invalidateQueries({ queryKey: ["target-progress"] });
      toast.success("Targets saved");
    } catch (e) {
      toast.error((e as Error).message);
    }
    setBusy(false);
  }

  function sameForAll(m: string) {
    const first = editable[0];
    if (!first) return;
    const v = shown(first.user_id, m, first.targets[m]);
    const next = { ...edits };
    for (const p of editable) next[key(p.user_id, m)] = v;
    setEdits(next);
  }

  return (
    <div className="space-y-3" data-targets>
      <p className="text-sm text-muted-foreground">
        Daily targets count today; monthly ones count this month. Money is in {cur}, your business currency: collected at the rate locked on each payment,
        booked at the rate of the day each deal was won. A change applies from today (daily) or this month (monthly); earlier days and months keep their
        targets. Leave a box empty for no target.
      </p>
      <div className="surface overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead className="text-start text-xs text-muted-foreground">
            <tr className="border-b">
              <th className="px-3 py-2 font-medium">Person</th>
              {ORDER.map((m) => (
                <th key={m} className="px-2 py-2 font-medium">
                  <div>{METRIC_LABEL[m]}{MONEY.has(m) ? ` (${cur})` : ""}</div>
                  {editable.length > 1 && (
                    <button className="text-[11px] text-primary hover:underline" onClick={() => sameForAll(m)}>
                      Same for all
                    </button>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y">
            {d.people.map((p) => (
              <tr key={p.user_id} data-target-row={p.name}>
                <td className="px-3 py-2 whitespace-nowrap">{p.name}</td>
                {ORDER.map((m) => (
                  <td key={m} className="px-2 py-1.5">
                    <Input
                      className="h-8 w-28"
                      inputMode={MONEY.has(m) ? "decimal" : "numeric"}
                      aria-label={`${METRIC_LABEL[m]} for ${p.name}`}
                      disabled={!p.editable}
                      title={p.editable ? undefined : "Your own targets are set by your manager or an admin"}
                      value={shown(p.user_id, m, p.targets[m])}
                      onChange={(e) => setEdits({ ...edits, [key(p.user_id, m)]: e.target.value })}
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Button disabled={busy || !Object.keys(edits).length} onClick={save}>
        Save targets
      </Button>
    </div>
  );
}

type Progress = { metric: string; period: string; target: number; actual: number; expected: number; status: string; unconverted?: Record<string, number> };

const TONE: Record<string, string> = {
  hit: "bg-emerald-500",
  on_track: "bg-emerald-500",
  behind: "bg-amber-500",
  not_started: "bg-muted-foreground/30",
};

function fmt(m: Progress, cur: string, v: number) {
  return MONEY.has(m.metric) ? formatMoney(v, cur, { compact: true }) : String(v);
}

function Bar({ m, cur }: { m: Progress; cur: string }) {
  const pct = m.target ? Math.min(100, Math.round((m.actual / m.target) * 100)) : 0;
  const pace = m.target ? Math.min(100, Math.round((m.expected / m.target) * 100)) : 0;
  const extra = Object.entries(m.unconverted ?? {});
  return (
    <div className="space-y-1" data-progress={m.metric} data-status={m.status}>
      <div className="flex items-baseline justify-between gap-2 text-xs">
        <span className="font-medium tabular-nums">
          {fmt(m, cur, m.actual)} / {fmt(m, cur, m.target)} {SHORT[m.metric]}
        </span>
        <span className={cn("text-[11px]", m.status === "behind" ? "text-amber-700 dark:text-amber-300" : "text-muted-foreground")}>
          {m.status === "hit" ? "Hit" : m.status === "behind" ? "Behind" : m.status === "on_track" ? "On track" : "Not started"}
        </span>
      </div>
      <div className="relative h-2 overflow-hidden rounded-full bg-muted">
        <div className={cn("h-full rounded-full", TONE[m.status])} style={{ width: `${pct}%` }} />
        {m.status !== "hit" && pace > 0 && <div className="absolute top-0 h-full w-px bg-foreground/40" style={{ left: `${pace}%` }} title="Where you should be by now" />}
      </div>
      {extra.length > 0 && <p className="text-[11px] text-muted-foreground">plus {extra.map(([c, v]) => formatMoney(v, c)).join(", ")} not converted (no rate yet)</p>}
    </div>
  );
}

function Group({ title, items, cur }: { title: string; items: Progress[]; cur: string }) {
  if (!items.length) return null;
  return (
    <div className="space-y-2">
      <h4 className="text-xs font-semibold text-muted-foreground">{title}</h4>
      {items.map((m) => (
        <Bar key={m.metric} m={m} cur={cur} />
      ))}
    </div>
  );
}

/** "me": my bars; "team" / "business": the total, plus one row per person (team). */
export function TargetProgress({ scope }: { scope: "me" | "team" | "business" }) {
  const data = useQuery({
    queryKey: ["target-progress", scope],
    queryFn: async () => unwrap(await api.GET("/api/v1/targets/progress", { params: { query: { scope } } })),
    refetchInterval: 60_000,
  });
  const [sortBehind, setSortBehind] = useState(true);
  if (!data.data) return null;
  const d = data.data;
  const cur = d.base_currency;
  const mine = scope === "me" ? (d.people[0]?.metrics ?? []) : d.total;
  if (!mine.length) return null;
  const share = (p: (typeof d.people)[number]) => Math.min(...p.metrics.map((m) => (m.target ? m.actual / m.target : 1)));
  const people = [...d.people].sort((a, b) => (sortBehind ? share(a) - share(b) : a.name.localeCompare(b.name)));
  return (
    <section className="surface space-y-4 p-4" data-target-progress={scope}>
      <h3 className="text-[13px] font-semibold">{scope === "me" ? "My targets" : scope === "team" ? "Team targets" : "Company targets"}</h3>
      <div className="grid gap-4 sm:grid-cols-2">
        <Group title="Today" items={mine.filter((m) => m.period === "day")} cur={cur} />
        <Group title="This month" items={mine.filter((m) => m.period === "month")} cur={cur} />
      </div>
      {scope === "team" && people.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-semibold text-muted-foreground">By person</h4>
            <button className="text-[11px] text-primary hover:underline" onClick={() => setSortBehind(!sortBehind)}>
              {sortBehind ? "Sort by name" : "Furthest behind first"}
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="text-start text-muted-foreground">
                <tr>
                  <th className="py-1 font-medium">Person</th>
                  {ORDER.map((m) => (
                    <th key={m} className="py-1 text-end font-medium">
                      {SHORT[m]}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y tabular-nums">
                {people.map((p) => (
                  <tr key={p.user_id}>
                    <td className="py-1.5">{p.name}</td>
                    {ORDER.map((m) => {
                      const x = p.metrics.find((y) => y.metric === m);
                      return (
                        <td key={m} className={cn("py-1.5 text-end", x?.status === "behind" && "text-amber-700 dark:text-amber-300", x?.status === "hit" && "text-emerald-700 dark:text-emerald-300")}>
                          {x ? `${Math.round((x.actual / x.target) * 100)}%` : "—"}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}
