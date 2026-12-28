import { useState } from "react";
import { Activity } from "lucide-react";
import { api, Badge, stamp, State, useData, useSession } from "./lib";

type Feed = {
  issued_at?: string;
  summary: { signal: string; total: number; errors: number; latest: string }[];
  rows: {
    service: string;
    signal: string;
    received_at: string;
    trace_id?: string;
    failed: boolean;
    detail: Record<string, string | number | boolean | null>;
  }[];
};

export default function Telemetry({
  path,
  version,
}: {
  path: string;
  version: number;
}) {
  const [visible, show] = useState(false);
  return (
    <section className="panel">
      <div className="row">
        <h2>
          <Activity /> Application telemetry
        </h2>
        <button aria-expanded={visible} onClick={() => show(!visible)}>
          {visible ? "Close telemetry" : "Open telemetry"}
        </button>
      </div>
      {visible && <FeedView path={path} version={version} />}
    </section>
  );
}

function FeedView({ path, version }: { path: string; version: number }) {
  const { allowed, refresh, poll } = useSession();
  const [trace, filter] = useState(""),
    [signal, choose] = useState(""),
    [secret, reveal] = useState(""),
    [busy, lock] = useState(false),
    [message, say] = useState("");
  const { data, error } = useData<Feed>(
    path + (trace ? "?trace=" + trace : signal ? "?signal=" + signal : ""),
    version,
    poll ? 10000 : 0,
  );
  if (!data) return <State error={error} />;
  async function change(operation: string) {
    if (
      busy ||
      (data?.issued_at &&
        !confirm(
          "Stop the current key immediately for all services in this environment?",
        ))
    )
      return;
    lock(true);
    say("");
    reveal("");
    try {
      const result = await api<{ token?: string }>(path + "/" + operation, {});
      reveal(result.token || "");
      say(
        result.token
          ? "Save this key now. It is shown only once."
          : "Ingestion key revoked.",
      );
      refresh();
    } catch (e) {
      say((e as Error).message);
    } finally {
      lock(false);
    }
  }
  return (
    <>
      {allowed("admin") && (
        <>
          <p>
            OTLP/HTTP · {location.origin} ·{" "}
            {data.issued_at
              ? "Key issued " + stamp(data.issued_at)
              : "No active key"}
          </p>
          <p>
            Set service.name on your exporter. New services are registered
            automatically in this environment. Only send data from trusted
            applications.
          </p>
          <div className="tools">
            <button disabled={busy} onClick={() => change("rotate")}>
              {data.issued_at ? "Rotate ingestion key" : "Create ingestion key"}
            </button>
            {data.issued_at && (
              <button disabled={busy} onClick={() => change("revoke")}>
                Revoke key
              </button>
            )}
          </div>
          <p role="status">{message}</p>
          {secret && (
            <>
              <label>
                Ingestion key
                <input
                  readOnly
                  autoComplete="off"
                  value={secret}
                  onFocus={(e) => e.target.select()}
                />
              </label>
              <button
                onClick={() => {
                  reveal("");
                  say("");
                }}
              >
                Hide key
              </button>
            </>
          )}
        </>
      )}
      <div className="grid">
        {["traces", "logs", "metrics"].map((signal) => {
          const s = data.summary.find((v) => v.signal === signal);
          return (
            <div key={signal}>
              <small>{signal === "traces" ? "Spans" : signal}</small>
              <h2>{s?.total || 0}</h2>
              <p>
                {s
                  ? (signal === "metrics" ? "" : s.errors + " errors · ") +
                    stamp(s.latest)
                  : "Waiting for data"}
              </p>
            </div>
          );
        })}
      </div>
      <div className="row">
        <h3>
          {trace ? "Trace details · first 200 records" : "Latest 50 records"}
        </h3>
        {trace ? (
          <button
            onClick={() => {
              choose("");
              filter("");
            }}
          >
            All signals
          </button>
        ) : (
          <select
            aria-label="Signal type"
            value={signal}
            onChange={(e) => choose(e.target.value)}
          >
            <option value="">All signals</option>
            <option value="traces">Spans</option>
            <option value="logs">Logs</option>
            <option value="metrics">Metrics</option>
          </select>
        )}
        <button onClick={refresh}>Refresh telemetry</button>
      </div>
      {trace && <code>{trace}</code>}
      {data.rows.map((r, i) => (
        <div className="entry" key={i}>
          <div className="row">
            <strong>
              {r.service} · {r.signal}
            </strong>
            {r.failed && <Badge value="failed" />}
            <time>{stamp(r.received_at)}</time>
          </div>
          <p>
            {Object.entries(r.detail)
              .filter(([k, v]) => k !== "time_ns" && v !== null && v !== false)
              .map(([k, v]) => k.replaceAll("_", " ") + " " + v)
              .join(" · ")}
          </p>
          {r.trace_id && !trace && (
            <button onClick={() => filter(r.trace_id!)}>
              Trace {r.trace_id.slice(0, 12)} →
            </button>
          )}
        </div>
      ))}
      {!data.rows.length && <p>No records in this environment yet.</p>}
    </>
  );
}
