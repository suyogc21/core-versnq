"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Question } from "@/components/public/hosted-form";
import type { components } from "@/lib/api/schema";

type Page = components["schemas"]["RegistrationPage"];

/** The customer's registration form (CR-04, Decision log #47): a one-time link sent after a
 * sale. They confirm their real details and upload documents; nothing here signs them in. */
export default function RegistrationPage() {
  const { token } = useParams<{ token: string }>();
  const base = `/api/v1/registration/${encodeURIComponent(token)}`;
  const [page, setPage] = useState<Page | null | "missing">(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const load = useCallback(async () => {
    const r = await fetch(base).catch(() => null);
    setPage(r?.ok ? ((await r.json()) as Page) : "missing");
  }, [base]);
  useEffect(() => {
    void load(); // eslint-disable-line react-hooks/set-state-in-effect -- loads once from the link
  }, [load]);

  async function upload(docId: string, file: File) {
    setBusy(docId);
    setErrors((e) => ({ ...e, [`doc:${docId}`]: "" }));
    try {
      const r = await fetch(`${base}/files?document=${docId}&name=${encodeURIComponent(file.name)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/octet-stream" },
        body: file,
      });
      const body = await r.json().catch(() => ({}));
      if (r.ok) setPage(body as Page);
      else setErrors((e) => ({ ...e, [`doc:${docId}`]: body.detail ?? "The upload failed. Please try again." }));
    } finally {
      setBusy(null);
    }
  }

  async function removeFile(fileId: string) {
    const r = await fetch(`${base}/files/${fileId}`, { method: "DELETE" });
    if (r.ok) setPage((await r.json()) as Page);
  }

  async function send(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = Object.fromEntries([...new FormData(e.currentTarget).entries()].map(([k, v]) => [k, String(v)]));
    setBusy("send");
    setErrors({});
    try {
      const r = await fetch(base, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
      const body = await r.json().catch(() => ({}));
      if (r.ok) setDone(body.thank_you);
      else setErrors(body.fields ?? { _form: body.detail ?? "Something went wrong. Please try again." });
    } catch {
      setErrors({ _form: "No connection. Please try again." });
    } finally {
      setBusy(null);
    }
  }

  if (page === null) return <Shell>Loading…</Shell>;
  if (page === "missing") return <Shell>This link doesn&apos;t work. Please ask your advisor for a new one.</Shell>;
  const accent = page.company.primary_color ?? undefined;
  return (
    <main className="min-h-dvh bg-muted/40 px-4 py-8">
      <div className="mx-auto w-full max-w-lg rounded-2xl border bg-background p-6 shadow-sm">
        <header className="mb-5 flex items-center gap-3">
          {page.company.logo_url && (
            // eslint-disable-next-line @next/next/no-img-element -- the company's own logo, any https address
            <img src={page.company.logo_url} alt="" className="h-9 w-auto max-w-32 object-contain" />
          )}
          <span className="text-sm text-muted-foreground">{page.company.name}</span>
        </header>
        {done ? (
          <p className="text-lg" role="status">
            {done}
          </p>
        ) : page.state === "submitted" ? (
          <p className="text-lg">This form was already sent. Thank you.</p>
        ) : page.state !== "open" ? (
          <p className="text-lg">This link has expired. Please ask your advisor for a new one.</p>
        ) : (
          <form onSubmit={send} noValidate className="space-y-4">
            <h1 className="text-2xl font-semibold">{page.title}</h1>
            {page.intro && <p className="whitespace-pre-line text-sm text-muted-foreground">{page.intro}</p>}
            {page.fields.map((f) => (
              <Question key={f.name} f={f} value={f.value} error={errors[f.name]} />
            ))}
            {page.documents.map((d) => (
              <div key={d.id} className="space-y-1.5 rounded-lg border p-3" data-doc={d.name}>
                <p className="text-sm font-medium">
                  {d.name}
                  {d.required && <span className="text-destructive"> *</span>}
                </p>
                {d.hint && <p className="text-xs text-muted-foreground">{d.hint}</p>}
                {(d.files ?? []).map((f) => (
                  <p key={String(f.id)} className="flex items-center gap-2 text-sm">
                    <span className="truncate">✓ {String(f.name)}</span>
                    <button type="button" className="text-xs text-muted-foreground underline" onClick={() => removeFile(String(f.id))}>
                      Remove
                    </button>
                  </p>
                ))}
                <input
                  type="file"
                  aria-label={`Upload ${d.name}`}
                  accept="application/pdf,image/jpeg,image/png"
                  disabled={busy === d.id}
                  className="block w-full text-sm"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) void upload(d.id, file);
                    e.target.value = "";
                  }}
                />
                <p className="text-xs text-muted-foreground">{busy === d.id ? "Uploading…" : "PDF, JPG or PNG, up to 10 MB."}</p>
                {errors[`doc:${d.id}`] && <p className="text-xs text-destructive">{errors[`doc:${d.id}`]}</p>}
              </div>
            ))}
            <input name="_gotcha" tabIndex={-1} autoComplete="off" aria-hidden className="hidden" />
            {errors._form && (
              <p className="text-sm text-destructive" role="alert">
                {errors._form}
              </p>
            )}
            <button
              type="submit"
              disabled={busy !== null}
              className="w-full rounded-lg bg-primary px-4 py-2.5 font-medium text-primary-foreground disabled:opacity-60"
              style={accent ? { background: accent } : undefined}
            >
              {busy === "send" ? "Sending…" : "Send"}
            </button>
          </form>
        )}
      </div>
    </main>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return <main className="grid min-h-dvh place-items-center p-6 text-center text-muted-foreground">{children}</main>;
}
