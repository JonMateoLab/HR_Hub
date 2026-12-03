/**
 * The only door to the engine. Never call `fetch` directly elsewhere (eslint enforces it).
 * Base URL: NEXT_PUBLIC_API_BASE_URL, default http://127.0.0.1:8100 (the chargeability API).
 */
export const API_BASE_URL = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8100").replace(/\/+$/, "");

export const ENGINE_DOWN_MESSAGE = "Engine unavailable — start the portal with arrancar-cargable.ps1";

export type ApiErrorKind = "network" | "http";

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | null;
  readonly detail: unknown;
  /** Whole error body (e.g. 503 from /api/ask also carries conversation_id and turn_id). */
  payload: unknown = null;

  constructor(kind: ApiErrorKind, message: string, status: number | null = null, detail: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.detail = detail;
  }
}

export type Query = Record<string, string | number | boolean | null | undefined>;

export interface ApiFetchOptions extends Omit<RequestInit, "body"> {
  query?: Query;
  /** Plain objects are sent as JSON; FormData is sent as multipart. */
  body?: FormData | Record<string, unknown>;
  signal?: AbortSignal;
}

export function apiUrl(path: string, query?: Query): string {
  const url = new URL(path.startsWith("/") ? path : `/${path}`, `${API_BASE_URL}/`);
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, String(v));
  }
  return url.toString();
}

function describeDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (detail === null || detail === undefined) return "";
  try {
    return JSON.stringify(detail);
  } catch {
    return String(detail);
  }
}

export async function apiFetch<T>(path: string, options: ApiFetchOptions = {}): Promise<T> {
  const { query, body, headers, ...rest } = options;
  const init: RequestInit = { ...rest, headers: { Accept: "application/json", ...(headers ?? {}) } };
  if (body instanceof FormData) {
    init.body = body;
  } else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }

  let res: Response;
  try {
    res = await fetch(apiUrl(path, query), init);
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError("network", ENGINE_DOWN_MESSAGE);
  }

  if (!res.ok) {
    let detail: unknown = null;
    let body: unknown = null;
    try {
      const payload: unknown = await res.json();
      body = payload;
      detail = payload && typeof payload === "object" && "detail" in payload ? (payload as { detail: unknown }).detail : payload;
    } catch {
      detail = res.statusText;
    }
    const err = new ApiError("http", describeDetail(detail) || `Error ${res.status}`, res.status, detail);
    err.payload = body;
    throw err;
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}
