"use client";

/** CR-08: WhatsApp alerts to the company's own people. The admin's settings (in Settings →
 * WhatsApp) and each person's own switch (in My account). */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";
import { relative } from "@/lib/crm";

type TeamAlerts = { on: boolean; kinds: string[]; quiet_from: string; quiet_to: string };

export function TeamAlertsTab() {
  const qc = useQueryClient();
  const data = useQuery({ queryKey: ["team-alerts"], queryFn: async () => unwrap(await api.GET("/api/v1/team-alerts")) });
  const [v, setV] = useState<TeamAlerts | null>(null);
  const [busy, setBusy] = useState(false);
  if (!data.data) return <p className="text-muted-foreground">Loading…</p>;
  const d = data.data;
  const s: TeamAlerts = v ?? { on: d.on ?? false, kinds: d.kinds ?? [], quiet_from: d.quiet_from ?? "21:00", quiet_to: d.quiet_to ?? "08:00" };
  const set = (patch: Partial<TeamAlerts>) => setV({ ...s, ...patch });
  async function save() {
    setBusy(true);
    try {
      unwrap(await api.PUT("/api/v1/team-alerts", { body: s }));
      setV(null);
      await qc.invalidateQueries({ queryKey: ["team-alerts"] });
      toast.success("Saved");
    } catch (e) {
      toast.error((e as Error).message);
    }
    setBusy(false);
  }
  return (
    <div className="space-y-5 text-sm" data-team-alerts>
      <p className="text-muted-foreground">
        Your reps and managers get their alerts on their own WhatsApp, from this number: a new lead for them, a lead nobody followed up, a missed call, a
        payment that arrived. These are not chats with leads; nothing is written on a lead&apos;s timeline. WhatsApp charges a small amount per alert (billed by
        Meta to your WhatsApp account).
      </p>
      {!d.number_connected && <p className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs">Connect the company number first (Number tab).</p>}
      <label className="flex items-center justify-between gap-2">
        <span className="font-medium">Send team alerts on WhatsApp</span>
        <Switch checked={s.on} onCheckedChange={(c) => set({ on: c })} aria-label="Send team alerts on WhatsApp" disabled={!d.number_connected} />
      </label>
      {d.template_status && (
        <p className="text-xs text-muted-foreground" data-template-status={d.template_status}>
          Alert template:{" "}
          {d.template_status === "approved"
            ? "approved by WhatsApp"
            : d.template_status === "pending"
              ? "waiting for WhatsApp's approval (usually minutes to a day); alerts start once it's approved"
              : `${d.template_status}${d.template_reason ? `: ${d.template_reason}` : ""}`}
        </p>
      )}
      <div className="space-y-2">
        <Label className="text-xs">Which alerts go to WhatsApp</Label>
        {Object.entries(d.choices).map(([k, label]) => (
          <label key={k} className="flex items-center justify-between gap-2">
            <span>{label}</span>
            <Switch
              checked={s.kinds.includes(k)}
              onCheckedChange={(c) => set({ kinds: c ? [...s.kinds, k] : s.kinds.filter((x) => x !== k) })}
              aria-label={label}
            />
          </label>
        ))}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1">
          <Label className="text-xs" htmlFor="quiet-from">
            Quiet from
          </Label>
          <Input id="quiet-from" type="time" value={s.quiet_from} onChange={(e) => set({ quiet_from: e.target.value })} />
        </div>
        <div className="space-y-1">
          <Label className="text-xs" htmlFor="quiet-to">
            Quiet until
          </Label>
          <Input id="quiet-to" type="time" value={s.quiet_to} onChange={(e) => set({ quiet_to: e.target.value })} />
        </div>
        <p className="text-[11px] text-muted-foreground sm:col-span-2">
          In quiet hours alerts stay in Versync and on phone notifications, not WhatsApp. Each person gets at most 20 WhatsApp alerts an hour, then one &quot;more are
          waiting&quot; message. Each person can switch theirs off in My account.
        </p>
      </div>
      <Button disabled={busy} onClick={save}>
        Save
      </Button>
      {d.recent_failures.length > 0 && (
        <div className="space-y-1">
          <Label className="text-xs">Recent alerts that could not be sent</Label>
          <ul className="space-y-1 text-xs text-muted-foreground">
            {d.recent_failures.map((f, i) => (
              <li key={i}>
                {relative(String(f.at))} · {String(f.user)}: {String(f.error)}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function MyWhatsAppAlerts() {
  const qc = useQueryClient();
  const mine = useQuery({ queryKey: ["my-wa-alerts"], queryFn: async () => unwrap(await api.GET("/api/v1/me/whatsapp-alerts")) });
  if (!mine.data) return null;
  const d = mine.data;
  async function toggle(on: boolean) {
    try {
      unwrap(await api.PUT("/api/v1/me/whatsapp-alerts", { body: { phone: d.phone, whatsapp_alerts: on } }));
      await qc.invalidateQueries({ queryKey: ["my-wa-alerts"] });
      toast.success(on ? "WhatsApp alerts on" : "WhatsApp alerts off");
    } catch (e) {
      toast.error((e as Error).message);
    }
  }
  return (
    <div className="space-y-2 text-sm" data-my-wa-alerts>
      <label className="flex items-center justify-between gap-2">
        <span>Send my alerts on WhatsApp{d.phone ? ` (${d.phone})` : ""}</span>
        <Switch checked={d.whatsapp_alerts} onCheckedChange={toggle} aria-label="Send my alerts on WhatsApp" />
      </label>
      {!d.phone && <p className="text-xs text-muted-foreground">Add your mobile number under &quot;My phone for calls&quot; above.</p>}
      {!d.company_on && <p className="text-xs text-muted-foreground">Starts once your company turns on WhatsApp team alerts.</p>}
    </div>
  );
}
