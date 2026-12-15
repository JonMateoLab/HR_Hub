/**
 * The only door to the engine. Never call `fetch` directly elsewhere (eslint enforces it).
 * Base URL: NEXT_PUBLIC_API_BASE_URL, default http://127.0.0.1:8100 (the chargeability API).
 */
export const API_BASE_URL = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8100").replace(/\/+$/, "");

export const ENGINE_DOWN_MESSAGE = "Engine unavailable — start the portal with arrancar-cargable.ps1";

/**
 * A snapshot build has no engine behind it.
 *
 * Tile hosts files, not programs, so a portal published there cannot ask anything of the Python engine. A build made
 * with NEXT_PUBLIC_SNAPSHOT=1 reads, instead of the network, the answers `backend/scripts/snapshot.py` recorded into
 * `snapshot/` beside the portal. Nothing else changes: the same screens, the same components, the same figures.
 *
 * The frozen copy holds one cut, every period, each filter on its own (a career level also inside its group), and the
 * questions the home page asks. A screen that asks for anything else is told so plainly rather than shown an empty table.
 *
 * The message does NOT name a reason. It used to say «one filter at a time, not combinations», which read as an
 * accusation and was often wrong: a single filter can miss too, when it was never recorded. What is always true is
 * that a published copy carries a fixed set of answers and this is not one of them, so that is what it says.
 */
export const SNAPSHOT = process.env.NEXT_PUBLIC_SNAPSHOT === "1";
export const SNAPSHOT_MISSING_MESSAGE =
  "Not in this frozen copy — a published copy carries a fixed set of answers, and this selection is not one of them. Clear a filter, or open the live portal.";
export const SNAPSHOT_NO_ENGINE_MESSAGE = "Not in this frozen copy — asking a question needs the engine, and a published copy has none.";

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

/**
 * The identity of a request, written the same way here and in `backend/scripts/snapshot.py`.
 *
 * Both sides must agree character for character or every lookup misses, so the form is deliberately dull: the path,
 * a bar, and the query as a JSON array of sorted pairs. No percent-encoding, which is where the two languages differ.
 */
function canonical(path: string, query?: Query): string {
  const pairs: [string, string][] = [];
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== null && v !== "") pairs.push([k, String(v)]);
  }
  pairs.sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
  return `${path}|${JSON.stringify(pairs)}`;
}

export interface SnapshotIndex {
  generated_at: string;
  as_of: string | null;
  requests: number;
  entries: Record<string, string>;
}

/**
 * Where the recorded answers sit, worked out from the portal's own scripts.
 *
 * A published tile lives under a prefix nobody knows at build time (`/view/<slug>/`), and Tile rewrites the script
 * tags of the served HTML but not URLs that JavaScript builds. So the portal reads its own `_next` script tag, which
 * Tile has already rewritten, and takes the prefix from it. Locally that is `/`, on Tile it is the tile's own root.
 */
export function snapshotRoot(): string {
  const tag = document.querySelector('script[src*="/_next/"]') as HTMLScriptElement | null;
  const i = tag ? tag.src.indexOf("/_next/") : -1;
  return i >= 0 ? tag!.src.slice(0, i + 1) : new URL(".", document.baseURI).toString();
}

let index: Promise<SnapshotIndex> | null = null;

export function snapshotIndex(): Promise<SnapshotIndex> {
  index ??= fetch(`${snapshotRoot()}snapshot/index.json`).then(async (res) => {
    if (!res.ok) throw new ApiError("http", "The frozen copy is missing its index.", res.status);
    return (await res.json()) as SnapshotIndex;
  });
  return index;
}

/**
 * A miss is NOT a 404.
 *
 * The engine answers 404 for a selection that has nobody in it, and the Report sheet turns that into «no data for this
 * combination of filters». A question this copy simply does not carry would then read as an empty cut, which is a lie
 * about the data. So a miss carries 501 — this copy cannot answer — and the sheet shows the reason instead.
 */
async function snapshotFetch<T>(path: string, query?: Query): Promise<T> {
  const idx = await snapshotIndex();
  const name = idx.entries[canonical(path, query)];
  if (!name) throw new ApiError("http", SNAPSHOT_MISSING_MESSAGE, 501);
  const res = await fetch(`${snapshotRoot()}snapshot/${name}.json`);
  if (!res.ok) throw new ApiError("http", SNAPSHOT_MISSING_MESSAGE, 501);
  const body: unknown = await res.json();
  // The engine's own refusals were recorded too, and are replayed as themselves: a selection with nobody in it must
  // still read as «no data», not as a gap in the copy.
  if (body && typeof body === "object" && "__error" in body) {
    const e = (body as { __error: { status: number; detail: unknown } }).__error;
    throw new ApiError("http", describeDetail(e.detail) || `Error ${e.status}`, e.status, e.detail);
  }
  return body as T;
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
  if (SNAPSHOT) {
    // A recorded answer is a GET and nothing else: anything with a body wanted the engine to do work.
    if (body !== undefined) throw new ApiError("http", SNAPSHOT_NO_ENGINE_MESSAGE, 501);
    return snapshotFetch<T>(path, query);
  }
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
