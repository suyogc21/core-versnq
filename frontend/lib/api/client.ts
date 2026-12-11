import createClient from "openapi-fetch";
import type { paths } from "./schema";

/**
 * The access token lives only in memory (never localStorage). The refresh token is an
 * httpOnly cookie the browser sends to /api/v1/auth automatically; we never see it.
 */
let accessToken: string | null = null;

export const tokenStore = {
  get: () => accessToken,
  set: (token: string | null) => {
    accessToken = token;
  },
};

let refreshing: Promise<boolean> | null = null;

/** Set when the sign-in ended because the account signed in on another device (one login is one
 * person, Dec 11); the sign-in page says so once. */
export const SIGNED_OUT_ELSEWHERE = "versync.signed-in-elsewhere";

/** One shared refresh at a time; resolves true when a new access token was stored. */
export function refreshAccessToken(): Promise<boolean> {
  refreshing ??= (async () => {
    try {
      const res = await fetch("/api/v1/auth/refresh", { method: "POST" });
      const body = await res.json().catch(() => null);
      if (!res.ok && body?.detail === "signed_in_elsewhere") sessionStorage.setItem(SIGNED_OUT_ELSEWHERE, "1");
      tokenStore.set(res.ok ? (body?.access_token ?? null) : null);
      return Boolean(body?.access_token);
    } catch {
      tokenStore.set(null);
      return false;
    }
  })().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function authFetch(request: Request): Promise<Response> {
  const send = () => {
    const req = request.clone();
    const token = tokenStore.get();
    if (token) req.headers.set("Authorization", `Bearer ${token}`);
    return fetch(req);
  };
  const res = await send();
  if (res.status !== 401 || new URL(request.url).pathname.startsWith("/api/v1/auth/")) {
    return res;
  }
  return (await refreshAccessToken()) ? send() : res;
}

export const api = createClient<paths>({ baseUrl: "", fetch: authFetch });
