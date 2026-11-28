"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema";
import { useFields } from "@/lib/crm";
import { useCustomerFields, useRequirements } from "@/lib/customers";
import { useRoles } from "@/lib/directory";

type Template = components["schemas"]["RegFormOut"];
type Field = { target: string; label: string; required: boolean };

const LINK_BTN = "inline-flex h-7 items-center rounded-md border px-2.5 font-medium hover:bg-accent";
const BUILTIN: [string, string][] = [
  ["first_name", "First name"],
  ["last_name", "Last name"],
  ["email", "Email"],
  ["phone", "Phone"],
  ["linkedin", "LinkedIn profile"],
];

export function useRegistrationTemplates() {
  return useQuery({ queryKey: ["registration-templates"], queryFn: async () => unwrap(await api.GET("/api/v1/registration-templates")) });
}

/** Settings: registration forms (CR-04). After a sale the customer gets a one-time link to give
 * their real details and upload documents; each form is for some sales roles. */
export function RegistrationForms() {
  const templates = useRegistrationTemplates();
  const [editing, setEditing] = useState<Template | "new" | null>(null);
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted-foreground">
        When a deal is won, the customer gets a one-time link (it expires) to give their real details and upload documents. What they send arrives as
        &quot;received&quot;, for your team to verify.
      </p>
      <div className="divide-y surface">
        {(templates.data ?? []).length === 0 && <p className="px-3 py-4 text-sm text-muted-foreground">No registration forms yet.</p>}
        {(templates.data ?? []).map((t) => (
          <button key={t.id} className="flex w-full items-center gap-3 px-3 py-2 text-start text-sm hover:bg-muted/50" onClick={() => setEditing(t)}>
            <span className={t.is_active ? "font-medium" : "font-medium text-muted-foreground line-through"}>{t.name}</span>
            <span className="text-xs text-muted-foreground">
              {t.fields.length} questions · {t.requirement_ids.length} documents · link valid {t.valid_days} days
            </span>
          </button>
        ))}
      </div>
      <Button size="sm" variant="outline" onClick={() => setEditing("new")}>
        <Plus /> New registration form
      </Button>
      {editing && <TemplateDialog template={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </div>
  );
}

function TemplateDialog({ template, onClose }: { template: Template | null; onClose: () => void }) {
  const qc = useQueryClient();
  const roles = useRoles();
  const reqs = useRequirements();
  const leadFields = useFields();
  const custFields = useCustomerFields();
  const [name, setName] = useState(template?.name ?? "Registration form");
  const [intro, setIntro] = useState(template?.intro ?? "");
  const [days, setDays] = useState(template?.valid_days ?? 7);
  const [active, setActive] = useState(template?.is_active ?? true);
  const [roleIds, setRoleIds] = useState<string[]>(template?.role_ids ?? []);
  const [docIds, setDocIds] = useState<string[]>(template?.requirement_ids ?? []);
  const [fields, setFields] = useState<Field[]>(
    template?.fields.map((f: { target: string; label: string; required?: boolean }) => ({ target: f.target, label: f.label, required: f.required ?? false })) ?? [
      { target: "first_name", label: "First name", required: true },
      { target: "last_name", label: "Last name", required: true },
      { target: "email", label: "Email", required: true },
      { target: "phone", label: "Phone", required: true },
    ],
  );
  const options: [string, string][] = [
    ...BUILTIN,
    ...(leadFields.data ?? []).filter((f) => f.type !== "calculated").map((f) => [`cf.${f.key}`, f.label] as [string, string]),
    ...(custFields.data ?? []).filter((f) => f.type !== "calculated").map((f) => [`ccf.${f.key}`, `${f.label} (customer)`] as [string, string]),
  ];
  const on = (t: string) => fields.find((f) => f.target === t);
  const toggle = (t: string, label: string) => setFields(on(t) ? fields.filter((f) => f.target !== t) : [...fields, { target: t, label, required: false }]);
  const flip = <T,>(list: T[], v: T) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

  async function save() {
    const body = { name, intro: intro || null, valid_days: days, is_active: active, role_ids: roleIds, requirement_ids: docIds, fields };
    try {
      if (template) unwrap(await api.PUT("/api/v1/registration-templates/{template_id}", { params: { path: { template_id: template.id } }, body }));
      else unwrap(await api.POST("/api/v1/registration-templates", { body }));
      qc.invalidateQueries({ queryKey: ["registration-templates"] });
      toast.success("Saved");
      onClose();
    } catch (e) {
      toast.error((e as Error).message);
    }
  }
  async function remove() {
    if (!template || !confirm(`Delete ${template.name}? If links were sent from it, it is switched off instead.`)) return;
    try {
      unwrap(await api.DELETE("/api/v1/registration-templates/{template_id}", { params: { path: { template_id: template.id } } }));
      qc.invalidateQueries({ queryKey: ["registration-templates"] });
      onClose();
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{template ? template.name : "New registration form"}</DialogTitle>
        </DialogHeader>
        <div className="space-y-4 text-sm">
          <div className="space-y-1.5">
            <Label htmlFor="rf-name">Name (the customer sees it as the title)</Label>
            <Input id="rf-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="rf-intro">Welcome text (optional)</Label>
            <textarea id="rf-intro" className="w-full rounded-md border bg-background px-3 py-2" rows={2} value={intro} onChange={(e) => setIntro(e.target.value)} maxLength={2000} />
          </div>
          <fieldset className="space-y-1.5">
            <legend className="font-medium">Questions</legend>
            {options.map(([t, label]) => {
              const f = on(t);
              return (
                <div key={t} className="flex items-center gap-2">
                  <input type="checkbox" aria-label={label} checked={!!f} onChange={() => toggle(t, label)} />
                  <span className="flex-1">{label}</span>
                  {f && (
                    <label className="flex items-center gap-1 text-xs text-muted-foreground">
                      <input type="checkbox" checked={f.required} onChange={() => setFields(fields.map((x) => (x.target === t ? { ...x, required: !x.required } : x)))} />
                      required
                    </label>
                  )}
                </div>
              );
            })}
          </fieldset>
          <fieldset className="space-y-1.5">
            <legend className="font-medium">Documents to upload</legend>
            {(reqs.data ?? []).length === 0 && <p className="text-xs text-muted-foreground">Add documents in the Document checklist tab first.</p>}
            {(reqs.data ?? [])
              .filter((r) => r.is_active)
              .map((r) => (
                <label key={r.id} className="flex items-center gap-2">
                  <input type="checkbox" checked={docIds.includes(r.id)} onChange={() => setDocIds(flip(docIds, r.id))} />
                  {r.name}
                  {r.is_required ? "" : <span className="text-xs text-muted-foreground">(optional)</span>}
                </label>
              ))}
          </fieldset>
          <fieldset className="space-y-1.5">
            <legend className="font-medium">For deals won by</legend>
            <p className="text-xs text-muted-foreground">Leave all unticked for every role.</p>
            {(roles.data ?? []).map((r) => (
              <label key={r.id} className="flex items-center gap-2">
                <input type="checkbox" checked={roleIds.includes(r.id)} onChange={() => setRoleIds(flip(roleIds, r.id))} />
                {r.name}
              </label>
            ))}
          </fieldset>
          <div className="flex items-center gap-3">
            <Label htmlFor="rf-days">Link works for</Label>
            <Input id="rf-days" type="number" min={1} max={60} className="w-20" value={days} onChange={(e) => setDays(Math.max(1, Math.min(60, Number(e.target.value) || 7)))} />
            <span>days</span>
            <label className="ms-auto flex items-center gap-2">
              <Switch checked={active} onCheckedChange={setActive} aria-label="Switched on" /> Switched on
            </label>
          </div>
        </div>
        <DialogFooter>
          {template && (
            <Button type="button" variant="ghost" className="me-auto text-muted-foreground hover:text-destructive" onClick={remove}>
              Delete
            </Button>
          )}
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={save} disabled={!name.trim() || fields.length === 0}>
            Save
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** On a won deal: the customer's registration link (CR-04): its state, copy it, share it on
 * WhatsApp or email, make a new one or stop it. */
export function RegistrationCard({ leadId, dealId, editable }: { leadId: string; dealId: string; editable: boolean }) {
  const qc = useQueryClient();
  const regs = useQuery({
    queryKey: ["registrations", leadId],
    queryFn: async () => unwrap(await api.GET("/api/v1/leads/{lead_id}/registrations", { params: { path: { lead_id: leadId } } })),
  });
  const mine = (regs.data ?? []).filter((r) => r.deal_id === dealId);
  const current = mine[0];
  const link = current?.token ? `${window.location.origin}/register/${current.token}` : null;
  const text = link ? `Please complete your registration here: ${link}` : "";
  const refresh = () => qc.invalidateQueries({ queryKey: ["registrations", leadId] });

  async function sendNew() {
    try {
      unwrap(await api.POST("/api/v1/deals/{deal_id}/registration", { params: { path: { deal_id: dealId } }, body: {} }));
      refresh();
      toast.success("A new link is ready");
    } catch (e) {
      toast.error((e as Error).message);
    }
  }
  async function stop() {
    if (!current || !confirm("Stop this link? The customer can no longer open it.")) return;
    try {
      unwrap(await api.POST("/api/v1/registrations/{registration_id}/cancel", { params: { path: { registration_id: current.id } } }));
      refresh();
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  const STATE: Record<string, string> = { sent: "Waiting for the customer", submitted: "Sent by the customer", expired: "Expired", cancelled: "Stopped" };
  return (
    <div className="space-y-2 text-xs" data-registration={current?.status ?? "none"}>
      {!current && <p className="text-muted-foreground">No registration link yet.</p>}
      {current && (
        <p>
          <span className="font-medium">{STATE[current.status] ?? current.status}</span>
          <span className="text-muted-foreground">
            {" · "}
            {current.status === "submitted" && current.submitted_at
              ? new Date(current.submitted_at).toLocaleDateString()
              : `until ${new Date(current.expires_at).toLocaleDateString()}`}
          </span>
        </p>
      )}
      {link && (
        <div className="flex flex-wrap gap-1.5">
          <Button size="sm" variant="outline" className="h-7" onClick={() => navigator.clipboard.writeText(link).then(() => toast.success("Link copied"))}>
            Copy link
          </Button>
          <a className={LINK_BTN} href={`https://wa.me/?text=${encodeURIComponent(text)}`} target="_blank" rel="noreferrer">
            WhatsApp
          </a>
          <a className={LINK_BTN} href={`mailto:?subject=${encodeURIComponent("Your registration")}&body=${encodeURIComponent(text)}`}>
            Email
          </a>
        </div>
      )}
      {editable && current?.status !== "submitted" && (
        <div className="flex gap-1.5">
          <Button size="sm" variant="ghost" className="h-7" onClick={sendNew}>
            {current ? "Make a new link" : "Make a link"}
          </Button>
          {current?.status === "sent" && (
            <Button size="sm" variant="ghost" className="h-7 text-muted-foreground" onClick={stop}>
              Stop link
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
