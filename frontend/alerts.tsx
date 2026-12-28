import { Ask } from "./knowledge";
import { useEffect, useState } from "react";
import {
  api,
  Badge,
  code,
  Incident,
  Pager,
  route,
  stamp,
  State,
  Timeline,
  useData,
  useSession,
} from "./lib";

type Analysis = {
  impact: { requests: number; failed: number };
  services: string[];
  edges: [string, string][];
  history: {
    case_id: string;
    ticket: string;
    service: string;
    linked: boolean;
    last_seen: string;
    resolved_at: string | null;
  }[];
  hypotheses: { title: string; evidence: string; check: string }[];
  warnings: string[];
  revisions: string[];
  releases: { repository: string; commit: string }[];
  timeline: { at: string; label: string }[];
  omitted: number;
};

function EvidencePanel({
  data: d,
  target,
}: {
  data: Analysis;
  target: string;
}) {
  return (
    <section aria-label="Incident evidence" className="rca">
      <h3>Impact on {target}</h3>
      <p>
        <strong>
          {d.impact.failed} of {d.impact.requests} retained traces had failures
        </strong>{" "}
        · Received from 10 minutes before to 2 minutes after the alert. Each
        trace counts once.
      </p>
      {d.services.length > 0 && (
        <p>Services with failed spans · {d.services.join(", ")}</p>
      )}
      {d.edges.length > 0 && (
        <>
          <h4>Observed dependencies</h4>
          <ul>
            {d.edges.map(([a, b]) => (
              <li key={a + ":" + b}>
                {a} → {b}
              </li>
            ))}
          </ul>
        </>
      )}
      {d.warnings.length > 0 && (
        <aside>
          <h4>Evidence to reconcile</h4>
          {d.warnings.map((w) => (
            <p key={w}>{w}</p>
          ))}
        </aside>
      )}
      <h4>Hypotheses to verify</h4>
      {d.hypotheses.length === 0 && (
        <p>Insufficient observations to suggest a cause.</p>
      )}
      {d.hypotheses.map((h, i) => (
        <article key={i}>
          <strong>{h.title}</strong>
          <p>{h.evidence}</p>
          <p>{h.check}</p>
        </article>
      ))}
      <h4>Incident timeline · UTC</h4>
      <p>
        Span times mark request starts. Nearby events alone do not establish a
        cause.
      </p>
      {d.timeline.map((item, i) => (
        <div className="rca-event" key={i}>
          <time dateTime={item.at}>
            {item.at.slice(0, 23).replace("T", " ")}
          </time>
          <span>{item.label}</span>
        </div>
      ))}
      {d.omitted > 0 && <p>{d.omitted} middle events omitted</p>}
      {d.revisions.map((sha) => (
        <p key={sha}>
          Failing revision · <code>{sha}</code>
        </p>
      ))}
      {d.releases.map((r) => (
        <p key={r.repository}>
          <a
            href={"https://github.com/" + r.repository + "/commit/" + r.commit}
            target="_blank"
            rel="noreferrer"
          >
            {r.repository} · {r.commit.slice(0, 12)}
          </a>
        </p>
      ))}
      <h4>Linked reports and earlier incidents</h4>
      {d.history.length === 0 && (
        <p>
          No linked reports or earlier service incidents in the last 30 days.
        </p>
      )}
      {d.history.map((h) => (
        <p key={h.case_id}>
          <a href={route(h.case_id)}>{h.ticket}</a> ·{" "}
          {h.linked ? "Same trace" : "Earlier · " + h.service} ·{" "}
          {h.resolved_at ? "Resolved" : "Open"} · {stamp(h.last_seen)}
        </p>
      ))}
    </section>
  );
}

type Findings = {
  analysis?: Analysis;
  root_cause?: {
    steps: { service: string; span: string; observation: string }[];
    probable: string | null;
    check: string;
  } | null;
  candidate: string | null;
  target: string;
  reason: string;
  exact: boolean;
  truncated: boolean;
  spans: number;
  failed: number;
  log_services: string[];
  repositories: string[];
  dependencies: string[];
  services: {
    name: string;
    spans: number;
    failures: number;
    exceptions: number;
    codes: number[];
  }[];
};

function Investigation({ report: r }: { report: Findings }) {
  return (
    <section className="entry" aria-label="Application investigation">
      <h3>
        {r.candidate
          ? "Investigate " + r.candidate + " first"
          : "Insufficient evidence to isolate a service"}
      </h3>
      {r.root_cause ? (
        <section aria-label="Root cause analysis">
          <h4>Failure chain</h4>
          <ol>
            {r.root_cause.steps.map((step, index) => (
              <li key={index}>
                <strong>{step.observation}</strong>
                {" · "}
                {step.service} · <code>{step.span}</code>
              </li>
            ))}
          </ol>
          <p>
            <strong>Probable root cause</strong>
            {" · "}
            {r.root_cause.probable ?? "Insufficient evidence"}
          </p>
          <p>{r.root_cause.check}</p>
        </section>
      ) : (
        <p>{r.reason}</p>
      )}
      <p>
        <strong>
          {r.exact
            ? "Linked trace"
            : "Service activity from 10 minutes before to 2 minutes after the alert"}
        </strong>
        {" · "}
        {r.failed} of {r.spans} unique spans failed
        {r.truncated && " · Latest 500 samples only"}
      </p>
      {r.analysis && <EvidencePanel data={r.analysis} target={r.target} />}
      {r.services.map((s) => (
        <p key={s.name}>
          <strong>{s.name}</strong>
          {" · "}
          {s.failures}/{s.spans} failed spans
          {s.codes.length > 0 && " · HTTP " + s.codes.join(", ")}
          {s.exceptions > 0 && " · Spans with exceptions " + s.exceptions}
          {r.log_services.includes(s.name) && " · Error logs"}
        </p>
      ))}
      {r.dependencies.length > 0 && (
        <p>
          Dependencies of {r.target} · {r.dependencies.join(", ")}
        </p>
      )}
      {r.repositories.length > 0 && (
        <p>
          Repositories for {r.target} · {r.repositories.join(", ")}
        </p>
      )}
    </section>
  );
}

type AgentJob = {
  status: string;
  started: string;
  finished?: string;
  seen: string;
  reason?: string;
  candidate?: string;
  model?: string;
  suggestion?: string;
  fallback?: string;
  baseline?: {
    recent: number;
    recent_failed: number;
    prior: number;
    prior_failed: number;
  };
  facts?: {
    service: string;
    trace?: string;
    failed: number;
    spans: number;
    codes: number[];
    exceptions: number;
    error_logs: boolean;
    dependencies: string[];
  };
  references?: {
    number: number;
    title: string;
    part?: number;
    updated_at?: string;
  }[];
};
function AgentReport({ job }: { job: AgentJob }) {
  const messages: Record<string, string> = {
    running: "Investigation in progress. You can leave this page.",
    failed: "Investigation failed. Check the worker and try again.",
    denied: "Investigation stopped because access changed.",
    expired: "Investigation expired or the alert closed.",
    stale: "New observations arrived. Run again for current evidence.",
    insufficient: "Insufficient evidence to isolate a service.",
    evidence_only: "Evidence only. No verified AI citation was available.",
    review: "Suggested check for human review",
  };
  const b = job.baseline,
    f = job.facts;
  return (
    <div className="entry">
      <strong role="status">{messages[job.status]}</strong>
      <p>
        Started {stamp(job.started)}{" "}
        {job.finished && " · Finished " + stamp(job.finished)}
      </p>
      {job.status !== "stale" && (
        <>
          {f && (
            <p>
              Trace analysis · {f.service} · {f.failed}/{f.spans} failed spans{" "}
              {f.codes.map((c) => "HTTP " + c).join(", ")}{" "}
              {f.error_logs && " · Error logs present"}
            </p>
          )}
          {job.reason && <p>{job.reason}</p>}
          {b && (
            <p>
              Failed spans in the 10 minutes ending {stamp(job.seen)} ·{" "}
              {b.recent ? b.recent_failed + "/" + b.recent : "No samples"} ·
              Previous 10 minutes ·{" "}
              {b.prior ? b.prior_failed + "/" + b.prior : "No samples"}
            </p>
          )}
          {job.suggestion && (
            <>
              <p>
                <strong>{job.model}</strong> · {job.suggestion}
              </p>
              {job.references?.map((r) => (
                <p key={r.number}>
                  [{r.number}] {r.title}
                  {r.part &&
                    " · Passage " + r.part + " · " + stamp(r.updated_at!)}
                </p>
              ))}
              <p>Verify this suggestion against the evidence before acting.</p>
            </>
          )}
          {job.fallback && <p>Local model result · {job.fallback}</p>}
        </>
      )}
    </div>
  );
}
type Alert = {
  ai_job?: AgentJob;
  investigation?: Findings;
  case_id: string;
  ticket: string;
  application: string;
  application_id: string;
  source: string;
  service: string;
  environment: string;
  team: string;
  priority: string;
  severity: string;
  occurrences: number;
  last_seen: string;
  due_at: string;
  overdue: boolean;
  trace_id?: string;
  acknowledged_at?: string;
  resolved_at?: string;
};
function Status({ item }: { item: Alert }) {
  return (
    <>
      <Badge value={item.priority} />{" "}
      <Badge
        value={
          item.resolved_at
            ? "resolved"
            : item.acknowledged_at
              ? "acknowledged"
              : "open"
        }
      />{" "}
      {item.overdue && <Badge value="SLA_missed" />}
    </>
  );
}

export function Inbox({ version }: { version: number }) {
  const { poll } = useSession();
  const [resolved, close] = useState(false),
    [offset, page] = useState(0);
  const { data, error } = useData<Alert[]>(
    "/alerts?resolved=" + resolved + "&offset=" + offset,
    version,
    poll ? 15000 : 0,
  );
  return (
    <section className="panel catalog">
      <div className="row">
        <h2>Inbound incidents</h2>
        <a href="#applications">Manage alert sources →</a>
      </div>
      <p>
        Sorted by priority, then most recent activity. Response time stops at
        acknowledgment or resolution.
      </p>
      <div className="tabs">
        {["Open", "Resolved"].map((s, i) => (
          <button
            key={s}
            aria-pressed={resolved === !!i}
            onClick={() => {
              close(!!i);
              page(0);
            }}
          >
            {s}
          </button>
        ))}
      </div>
      {!data?.length ? (
        <State
          error={error}
          empty={data ? "No alerts on this page." : undefined}
        />
      ) : (
        data.slice(0, 50).map((r) => (
          <a className="entry" key={r.case_id} href={route(r.case_id)}>
            <div className="row">
              <strong>
                {code(r.case_id)} · {r.ticket}
              </strong>
              <span>
                <Status item={r} />
              </span>
            </div>
            <p>
              {r.application || "Removed application"} / {r.environment} /{" "}
              {r.service} · {r.source} · {r.team}
            </p>
            <p>
              {r.occurrences} observations · Last seen {stamp(r.last_seen)} ·
              Response due {stamp(r.due_at)}
            </p>
          </a>
        ))
      )}
      <Pager offset={offset} set={page} more={(data?.length || 0) > 50} />
    </section>
  );
}

export function AlertView({
  incident,
  version,
}: {
  incident: Incident;
  version: number;
}) {
  const { allowed, poll, refresh } = useSession(),
    url = "/incidents/" + incident.id;
  const [revision, update] = useState(0);
  const { data: r, error } = useData<Alert>(
    url + "/alert",
    version + revision,
    poll ? 15000 : 0,
  );
  const [busy, lock] = useState(false),
    [message, say] = useState("");
  useEffect(() => {
    if (r?.ai_job?.status !== "running") return;
    const timer = setTimeout(() => update((n) => n + 1), 4000);
    return () => clearTimeout(timer);
  }, [r]);
  async function run() {
    lock(true);
    say("");
    try {
      await api(url + "/agents", {});
      update((n) => n + 1);
      refresh();
    } catch (e) {
      say((e as Error).message);
    } finally {
      lock(false);
    }
  }
  async function act(action: string, team?: string) {
    lock(true);
    say("");
    try {
      await api(url + "/triage", { action, team });
      refresh();
      say("Triage saved.");
    } catch (e) {
      say((e as Error).message);
    } finally {
      lock(false);
    }
  }
  if (!r) return <State error={error} />;
  return (
    <section className="panel catalog">
      <a href="#alerts">← Alert inbox</a>
      <h3>{incident.ticket}</h3>
      <Status item={r} />
      <p>
        {r.application || "Removed application"} / {r.environment} / {r.service}{" "}
        · {r.source} · {r.severity}
      </p>
      <p>
        {r.occurrences} observations · Last seen {stamp(r.last_seen)}
      </p>
      <p>
        Team · {r.team} · Response due {stamp(r.due_at)}
      </p>
      {r.acknowledged_at && <p>Acknowledged {stamp(r.acknowledged_at)}</p>}
      {r.resolved_at && <p>Resolved {stamp(r.resolved_at)}</p>}
      {r.investigation && <Investigation report={r.investigation} />}
      {r.trace_id && <Trace item={r} />}
      {(r.ai_job || (!r.resolved_at && allowed("admin", "investigator"))) && (
        <section aria-label="Investigation agents">
          <h3>Investigation agents</h3>
          {r.ai_job && <AgentReport job={r.ai_job} />}
          {!r.resolved_at && allowed("admin", "investigator") && (
            <>
              <p>
                Compare trace failures and consult workspace runbooks with local
                AI. No changes will be made to your application.
              </p>
              <button
                className="primary"
                disabled={busy || r.ai_job?.status === "running"}
                onClick={run}
              >
                Run AI investigation
              </button>
            </>
          )}
        </section>
      )}
      {!r.resolved_at && allowed("admin", "investigator") && (
        <>
          <form
            className="tools"
            onSubmit={(e) => {
              e.preventDefault();
              void act(
                "assign",
                String(new FormData(e.currentTarget).get("team")),
              );
            }}
          >
            <input
              aria-label="Assign team"
              name="team"
              required
              maxLength={60}
              defaultValue={r.team}
            />
            <button disabled={busy}>Assign team</button>
          </form>
          <div className="tools">
            {!r.acknowledged_at && (
              <button
                className="primary"
                disabled={busy}
                onClick={() => act("acknowledge")}
              >
                Acknowledge
              </button>
            )}
            <button
              disabled={busy}
              onClick={() => confirm("Resolve this alert?") && act("resolve")}
            >
              Resolve alert
            </button>
          </div>
        </>
      )}
      <p role="status">{message}</p>
      <Ask
        key={r.case_id}
        initial={(r.service + " " + incident.ticket).slice(0, 500)}
      />
      <h3>Activity</h3>
      <Timeline rows={incident.timeline} />
    </section>
  );
}

function Trace({ item }: { item: Alert }) {
  const { data, error } = useData<{
    rows: {
      service: string;
      signal: string;
      failed: boolean;
      detail: { http?: number; duration_ms?: number; severity?: string };
    }[];
  }>(
    "/applications/" +
      item.application_id +
      "/telemetry/" +
      item.environment +
      "?trace=" +
      item.trace_id,
  );
  return (
    <details>
      <summary>Related telemetry · {item.trace_id}</summary>
      {!data?.rows.length ? (
        <State
          error={error}
          empty={data ? "No retained samples." : undefined}
        />
      ) : (
        data.rows.map((s, i) => (
          <p key={i}>
            {s.service} · {s.signal} {s.detail.severity} {s.detail.http}{" "}
            {s.detail.duration_ms !== undefined && s.detail.duration_ms + " ms"}{" "}
            {s.failed && <Badge value="failed" />}
          </p>
        ))
      )}
    </details>
  );
}

export function Sources({ id, env }: { id: string; env: string }) {
  const { allowed, snapshot } = useSession();
  const [source, choose] = useState("webhook"),
    [key, show] = useState(""),
    [message, say] = useState(""),
    [busy, lock] = useState(false);
  const base = "/applications/" + id + "/alerts/" + env + "/";
  async function submit(path: string, body: unknown) {
    lock(true);
    say("");
    show("");
    try {
      const result = await api<{ id?: string; key?: string }>(
        base + path,
        body,
      );
      if (result.id) location.hash = route(result.id);
      else {
        show(result.key || "");
        say(
          result.key
            ? "Copy this secret now. It is shown once."
            : "Channel revoked.",
        );
      }
    } catch (e) {
      say((e as Error).message);
    } finally {
      lock(false);
    }
  }
  if (
    !allowed("admin", "investigator", "support") ||
    snapshot.tenant === "south"
  )
    return null;
  return (
    <section className="panel">
      <details
        onToggle={(e) => {
          if (!e.currentTarget.open) {
            show("");
            say("");
          }
        }}
      >
        <summary>Alert sources and support form</summary>
        <p>
          Failed spans and error logs automatically enter the{" "}
          <a href="#alerts">alert inbox</a>. Add a support report for {env}{" "}
          below. Omit personal data and secrets.
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            void submit("support", {
              title: f.get("title"),
              trace_id: f.get("trace_id") || null,
              service: f.get("service"),
              severity: f.get("severity"),
              event_id: crypto.randomUUID(),
            });
          }}
        >
          <label>
            Customer issue
            <input name="title" required maxLength={240} />
          </label>
          <label>
            Request trace ID (optional)
            <input name="trace_id" pattern="[a-f0-9]{32}" maxLength={32} />
          </label>
          <label>
            Affected service
            <input
              name="service"
              required
              defaultValue="support"
              maxLength={80}
            />
          </label>
          <label>
            Severity
            <select name="severity" defaultValue="medium">
              {["low", "medium", "high", "critical"].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          <button className="primary" disabled={busy}>
            Submit report
          </button>
        </form>
        {allowed("admin") && (
          <>
            <label>
              Incoming webhook
              <select
                disabled={busy}
                value={source}
                onChange={(e) => {
                  choose(e.target.value);
                  show("");
                  say("");
                }}
              >
                <option value="webhook">REST / JSON</option>
                <option value="alertmanager">Alertmanager</option>
                <option value="github">GitHub Issues</option>
                <option value="email">Forwarded email</option>
              </select>
            </label>
            <code>
              {location.origin}/hooks/{snapshot.tenant}/{id}/{env}/{source}
            </code>
            <p>
              {source === "github"
                ? "Use the secret for GitHub webhook signatures."
                : "Send the secret as a bearer token from a trusted server."}
            </p>
            <div className="tools">
              {["rotate", "revoke"].map((op) => (
                <button
                  key={op}
                  disabled={busy}
                  onClick={() =>
                    confirm(
                      "Invalidate any previous secret for " +
                        source +
                        " in " +
                        env +
                        "?",
                    ) && submit(source + "/" + op, {})
                  }
                >
                  {op === "rotate"
                    ? "Create or rotate secret"
                    : "Revoke secret"}
                </button>
              ))}
            </div>
            {key && (
              <>
                <label>
                  Channel secret
                  <input
                    readOnly
                    value={key}
                    onFocus={(e) => e.target.select()}
                  />
                </label>
                <button
                  onClick={() => {
                    show("");
                    say("");
                  }}
                >
                  Hide secret
                </button>
              </>
            )}
          </>
        )}
        <p role="status">{message}</p>
      </details>
    </section>
  );
}
