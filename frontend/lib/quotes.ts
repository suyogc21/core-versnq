import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";

/** Quotations (CR-03). */
export const QUOTE_STATUS: Record<string, string> = {
  draft: "Draft",
  sent: "Sent",
  accepted: "Accepted",
  declined: "Declined",
  expired: "Expired",
  invoiced: "Invoiced",
};

export function useQuote(id: string) {
  return useQuery({ queryKey: ["quote", id], queryFn: async () => unwrap(await api.GET("/api/v1/quotes/{quote_id}", { params: { path: { quote_id: id } } })) });
}

export function useQuotes(query: { deal_id?: string; lead_id?: string; status?: string } = {}, enabled = true) {
  return useQuery({ queryKey: ["quotes", query], enabled, queryFn: async () => unwrap(await api.GET("/api/v1/quotes", { params: { query } })) });
}

export async function openQuotePdf(id: string, download = false) {
  const res = await api.GET("/api/v1/quotes/{quote_id}/pdf", { params: { path: { quote_id: id }, query: { download } }, parseAs: "blob" });
  if (res.error || !res.data) throw new Error("Could not open the file");
  const href = URL.createObjectURL(res.data as Blob);
  if (download) {
    const a = document.createElement("a");
    a.href = href;
    a.download = "";
    a.click();
  } else window.open(href, "_blank", "noopener");
}
