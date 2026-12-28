import { createContext, useContext, useEffect, useState } from "react";
import {
  ChevronRight,
  ChevronLeft,
  LoaderCircle,
  Inbox,
  ShieldAlert,
} from "lucide-react";
export type Snapshot = {
  organization?: { name: string; workspace: string };
  tenant: string;
  roles: string[];
  totals: Record<string, number>;
  daily: { day: string; total: number; reviewed: number }[];
  counts: {
    attempts: number;
    succeeded: number;
    verified: number;
    evidence: number;
    runs: number;
  };
};
export type Case = {
  id: string;
  ticket: string;
  scenario: string;
  status: string;
  created_at: string;
  initial?: string;
  verdict?: string;
  baseline?: string;
  elapsed_ms?: number;
  evidence_count?: number;
};
export type Evidence = {
  id: string;
  signal: string;
  source: string;
  detail: string;
};
export type Agent = {
  case_id: string;
  run_id: string;
  agent: string;
  status: string;
  started_at: string;
  duration: number | null;
};
export type EventRow = {
  stage: string;
  at: string;
  detail: Record<string, string>;
};
type Review = {
  verdict: string;
  reason: string;
  next_check: string;
  evidence_ids: string[];
};
export type Incident = Case & {
  timeline: EventRow[];
  run_id?: string;
  result?: {
    review: Review;
    hypothesis: Review;
    evidence: Evidence[];
    report: { internal: string; customer_draft: string };
    elapsed_ms: number;
    a2a_calls: number;
    mcp_calls: number;
  };
};
export type Binding = {
  patch_id: string;
  repository: string;
  base_revision: string;
  digest: string;
  action: "draft_pr";
};
export type Patch = {
  lifecycle?: import("./lifecycle").Observation;
  binding: Binding;
  case_id: string;
  created_at: string;
  status: string;
  note?: string;
  url?: string;
  publication_error?: string;
};
type Check = {
  observed: [string, number, number];
  controls: Record<string, boolean>;
  dependencies: boolean;
  regression?: string;
};
export type QA = {
  qa?: import("./quality").QualityReport;
  base_revision: string;
  digest: string;
  diff: string;
  before: Check;
  after: Check;
  evidence_ids: string[];
  test: { fault: string; expected: (string | number)[] };
  explanation: string;
  sensitive_change: boolean;
  static_checks: string[];
  image: string;
};
export type Packet = Patch & {
  ticket: string;
  review: Review;
  evidence: Evidence[];
  verification: QA;
  audit: EventRow[];
};
export type Session = {
  snapshot: Snapshot;
  refresh: () => void;
  poll: boolean;
  temporal: boolean;
  allowed: (...roles: string[]) => boolean;
};
export const Context = createContext<Session | null>(null);
export const useSession = () => useContext(Context)!;
export const pretty = (s?: string) => (s ? s.replaceAll("_", " ") : "—");
export const stamp = (date: string) =>
  date
    ? new Date(date).toLocaleString("en-US", {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      })
    : "—";
export const code = (id: string) => "INC-" + id.slice(0, 8).toUpperCase();
export const route = (id: string) => "#case/" + id;
export const ms = (n?: number | null) =>
  n == null
    ? "—"
    : n < 1000
      ? Math.round(n) + " ms"
      : (n / 1000).toFixed(2) + " s";
export const path = (p: Patch) =>
  "/incidents/" + p.case_id + "/patches/" + p.binding.patch_id;
export async function api<T>(
  url: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const r = await fetch(url, {
    cache: "no-store",
    signal,
    ...(body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }),
  });
  if (r.status === 401) {
    window.dispatchEvent(new Event("expired"));
    throw Error("Sign in to continue.");
  }
  const data = await r.json().catch(() => null);
  if (!r.ok || !data)
    throw Error(
      typeof data?.detail === "string"
        ? data.detail
        : "Request failed (" + r.status + "). Try again.",
    );
  return data;
}
export function useData<T>(url: string, version = 0, interval = 0) {
  const [state, set] = useState<{ url: string; data?: T; error?: string }>({
    url: "",
  });
  useEffect(() => {
    if (!url) return;
    const abort = new AbortController();
    let timer: number;
    async function read() {
      try {
        const data = await api<T>(url, undefined, abort.signal);
        if (!abort.signal.aborted) set({ url, data });
      } catch (e) {
        if (!abort.signal.aborted) set({ url, error: (e as Error).message });
      }
      if (interval && !abort.signal.aborted)
        timer = window.setTimeout(read, interval);
    }
    read();
    return () => {
      abort.abort();
      clearTimeout(timer);
    };
  }, [url, version, interval]);
  return state.url === url ? state : { url };
}
export function State({ error, empty }: { error?: string; empty?: string }) {
  return (
    <div className="empty" role="status">
      {error ? (
        <ShieldAlert />
      ) : empty ? (
        <Inbox />
      ) : (
        <LoaderCircle className="spin" />
      )}
      {error || empty || "Loading…"}
    </div>
  );
}
export function Badge({ value }: { value: string }) {
  return (
    <span className={"badge " + value}>
      <i />
      {pretty(value)}
    </span>
  );
}
export function Pager({
  offset,
  set,
  more,
}: {
  offset: number;
  set: (o: number) => void;
  more: boolean;
}) {
  return !offset && !more ? null : (
    <div className="pager">
      <button disabled={!offset} onClick={() => set(offset - 50)}>
        <ChevronLeft />
        Previous
      </button>
      Page {1 + offset / 50}
      <button disabled={!more} onClick={() => set(offset + 50)}>
        Next
        <ChevronRight />
      </button>
    </div>
  );
}
export function EvidenceList({
  rows,
  cited = [],
}: {
  rows: Evidence[];
  cited?: string[];
}) {
  return !rows.length ? (
    <State empty="No evidence recorded." />
  ) : (
    <div className="evidence">
      {rows.map((r) => (
        <div className="entry" key={r.id}>
          <div className="row">
            <strong>{pretty(r.signal)}</strong>
            {cited.includes(r.id) && <small className="cite">Cited</small>}
          </div>
          <p>{r.detail}</p>
          <code>{r.id}</code>
        </div>
      ))}
    </div>
  );
}
export function Timeline({ rows }: { rows: EventRow[] }) {
  return (
    <ol className="timeline">
      {rows.map((r, i) => (
        <li key={i}>
          <strong>{pretty(r.stage)}</strong>
          <time>{stamp(r.at)}</time>
          {Object.keys(r.detail).length > 0 && (
            <p>
              {Object.entries(r.detail)
                .map(
                  ([key, v]) =>
                    pretty(key) +
                    " · " +
                    (typeof v === "object" ? JSON.stringify(v) : v),
                )
                .join(" / ")}
            </p>
          )}
        </li>
      ))}
    </ol>
  );
}
