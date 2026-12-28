import { useState } from "react";
import Connections from "./connections";
import Evaluation from "./evaluation";
import {
  Layers,
  Workflow,
  Database,
  ShieldCheck,
  ArrowUpRight,
  Activity,
} from "lucide-react";
import {
  useSession,
  useData,
  Case,
  Agent,
  Evidence,
  Pager,
  Badge,
  State,
  route,
  code,
  ms,
  pretty,
  stamp,
} from "./lib";
function Overview({ version }: { version: number }) {
  const {
    snapshot: { totals, daily, counts },
  } = useSession();
  const [days, set] = useState(7);
  const series = Array.from({ length: days }, (_, i) => {
    const day = new Date(Date.now() - (days - i - 1) * 86400000)
      .toISOString()
      .slice(0, 10);
    return daily.find((x) => x.day === day) || { day, total: 0, reviewed: 0 };
  });
  const max = Math.max(1, ...series.map((d) => d.total)),
    total = Object.values(totals).reduce((a, b) => a + b, 0);
  const ratio = total ? Math.round((100 * (totals.reviewed || 0)) / total) : 0;
  return (
    <>
      <div className="metrics">
        {(
          [
            ["Incidents", total, Layers, "incidents"],
            ["Investigations", counts.runs, Workflow, "investigations"],
            ["Evidence records", counts.evidence, Database, "evidence"],
            ["Verified patches", counts.verified, ShieldCheck, "reviews"],
          ] as const
        ).map(([name, n, Icon, url]) => (
          <a className="panel metric" key={url} href={"#" + url}>
            <Icon />
            <span>{name}</span>
            <strong>{n}</strong>
          </a>
        ))}
      </div>
      <div className="split">
        <section className="panel">
          <div className="row">
            <h2>Incident volume</h2>
            <select
              aria-label="Period"
              value={days}
              onChange={(e) => set(+e.target.value)}
            >
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
            </select>
          </div>
          <p>
            <i className="dot" /> Reviewed <i className="dot pale" /> Other ·
            UTC
          </p>
          <div className="bars">
            {series.map((d, i) => (
              <div
                key={d.day}
                title={
                  d.day +
                  " · " +
                  d.total +
                  " incidents, " +
                  d.reviewed +
                  " reviewed"
                }
              >
                <div style={{ height: (100 * d.total) / max + "%" }}>
                  <b>{d.total || ""}</b>
                  <div
                    style={{
                      height: (100 * d.reviewed) / (d.total || 1) + "%",
                    }}
                  />
                </div>
                <time>
                  {days === 7 || i % 6 === 0
                    ? d.day.slice(5).replace("-", "/")
                    : ""}
                </time>
              </div>
            ))}
          </div>
        </section>
        <section className="panel">
          <h2>Incident status</h2>
          <div
            className="ring"
            style={{
              background:
                "conic-gradient(var(--accent) " + ratio + "%,#eceef7 0)",
            }}
          >
            <div>
              <strong>{ratio}%</strong>Reviewed
            </div>
          </div>
          {["reviewed", "running", "new", "failed", "resolved"].map((k) => (
            <div className="row stat" key={k}>
              <Badge value={k} />
              <b>{totals[k] || 0}</b>
            </div>
          ))}
        </section>
      </div>
      <section className="panel">
        <div className="row">
          <h2>Recent incidents</h2>
          <a href="#incidents">
            View all <ArrowUpRight />
          </a>
        </div>
        <Views page="recent" version={version} />
      </section>
    </>
  );
}
type Entry = Case &
  Agent & {
    payload: Evidence;
    subject: string;
    action: string;
    at: string;
    outcome: string;
    collected_at: string;
  };
export default function Views({
  page,
  version,
  preference,
}: {
  page: string;
  version: number;
  preference?: () => void;
}) {
  const {
    snapshot: { tenant, roles, counts, organization },
    poll,
    temporal,
    allowed,
  } = useSession();
  const [offset, set] = useState(0),
    [q, search] = useState(""),
    [status, filter] = useState("");
  const audit = page === "audit",
    agents = page === "agents",
    evidence = page === "evidence",
    recent = page === "recent",
    evaluation = page === "evaluations",
    cases = !audit && !agents && !evidence;
  const blocked = audit && !allowed("admin", "auditor");
  const params = new URLSearchParams({
    offset: String(offset),
    q: q.replace(/^INC-/i, ""),
    status,
    investigations: String(page === "investigations" || evaluation),
  });
  const { data, error } = useData<Entry[]>(
    blocked || ["overview", "settings", "integrations"].includes(page)
      ? ""
      : "/dashboard/" + (cases ? "cases" : page) + "?" + params,
    version,
    poll && !audit ? 30000 : 0,
  );
  if (page === "overview") return <Overview version={version} />;
  if (blocked)
    return (
      <State empty="Audit logs are available to administrators and auditors." />
    );
  if (page === "settings")
    return (
      <section className="panel">
        <h2>
          {organization?.workspace || tenant} · {roles.join(", ")}
        </h2>
        <label>
          <input type="checkbox" checked={poll} onChange={preference} /> Refresh
          operational data every 30 seconds
        </label>
        <p>
          Active investigations refresh automatically. Audit and approval
          records refresh manually.
        </p>
        <a href="/classic">Open classic console ↗</a>
      </section>
    );
  if (page === "integrations" && allowed("admin") && tenant !== "south")
    return (
      <>
        <p>
          Manage connections for <strong>{organization?.name || tenant}</strong>
          . Saved settings apply to new requests. Optional read-only history and
          draft publishing use separate GitHub tokens.
        </p>
        <code>{tenant}</code>
        <Connections version={version} />
      </>
    );
  if (page === "integrations")
    return (
      <>
        <p>
          {tenant.startsWith("org_") ? (
            <>
              Choose <strong>New incident → Live workspace checkout</strong> to
              generate a local order and collect evidence for this workspace.
              Service availability is checked during investigation.
            </>
          ) : (
            "Configured workflow routes · service availability is checked when a workflow runs."
          )}
        </p>
        <div className="grid">
          {[
            ["Keycloak", "OIDC sign-in"],
            ["OPA", "Tenant and role policies"],
            ["PostgreSQL", "Incident and audit storage"],
            ["Orchestration", temporal ? "Temporal" : "Inline or unavailable"],
            ["Prometheus", "Metrics"],
            ["Loki", "Application logs"],
            ["Tempo", "Distributed traces"],
            ...(tenant.startsWith("org_")
              ? [
                  [
                    "Sandbox QA",
                    "Duplicate charges and invalid quotes require matching GitHub code evidence. A separate approver authorizes draft creation.",
                  ],
                ]
              : []),
            ...(tenant === "north"
              ? [["GitHub", "Change evidence and approved drafts"]]
              : tenant.startsWith("org_")
                ? [
                    [
                      "GitHub",
                      "Ask an administrator to configure GitHub for " +
                        tenant +
                        ".",
                    ],
                  ]
                : []),
          ].map(([name, detail]) => (
            <section className="panel" key={name}>
              <Activity />
              <h2>{name}</h2>
              <p>{detail}</p>
            </section>
          ))}
        </div>
      </>
    );
  const headers = audit
    ? ["Time", "Subject", "Action", "Outcome", "Case"]
    : agents
      ? ["Agent", "Status", "Incident", "Started", "Duration"]
      : evidence
        ? ["Signal", "Detail", "Incident", "Collected"]
        : evaluation
          ? ["Incident", "Baseline", "Initial", "Review", "Time"]
          : ["Incident", "Status", "Source", "Verdict", "Created"];
  return (
    <div className={recent ? "" : "panel"}>
      {agents && (
        <h2>
          {counts.succeeded} successful attempts / {counts.attempts} total
        </h2>
      )}
      {evaluation && <Evaluation version={version} />}
      {!recent && !agents && !audit && (
        <div className="tools">
          <input
            type="search"
            maxLength={160}
            placeholder={
              evidence
                ? "Search evidence or incident ID"
                : "Search tickets or incident ID"
            }
            value={q}
            onChange={(e) => {
              search(e.target.value);
              set(0);
            }}
          />
          {cases && (
            <select
              aria-label="Status"
              value={status}
              onChange={(e) => {
                filter(e.target.value);
                set(0);
              }}
            >
              <option value="">All statuses</option>
              {[
                "reviewed",
                "running",
                "failed",
                ...(page === "incidents" ? ["new", "resolved"] : []),
              ].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          )}
        </div>
      )}
      {!data?.length ? (
        <State
          error={error}
          empty={data ? "No matching records." : undefined}
        />
      ) : (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {headers.map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.slice(0, recent ? 5 : 50).map((r, i) => {
                const id = r.case_id || r.id,
                  link = id ? <a href={route(id)}>{code(id)}</a> : "—";
                const cells = audit
                  ? [stamp(r.at), r.subject, pretty(r.action), r.outcome, link]
                  : agents
                    ? [
                        pretty(r.agent),
                        <Badge value={r.status} />,
                        link,
                        stamp(r.started_at),
                        ms(r.duration),
                      ]
                    : evidence
                      ? [
                          pretty(r.payload.signal),
                          <details>
                            <summary>
                              {r.payload.source} · {r.payload.id}
                            </summary>
                            {r.payload.detail}
                          </details>,
                          link,
                          stamp(r.collected_at),
                        ]
                      : evaluation
                        ? [
                            link,
                            pretty(r.baseline),
                            pretty(r.initial),
                            pretty(r.verdict),
                            ms(r.elapsed_ms),
                          ]
                        : [
                            <a href={route(id)}>
                              {code(id)}
                              <span className="ticket">{r.ticket}</span>
                            </a>,
                            <Badge value={r.status} />,
                            r.scenario.split(":")[0],
                            pretty(r.verdict),
                            stamp(r.created_at),
                          ];
                return (
                  <tr key={i}>
                    {cells.map((v, j) => (
                      <td key={j}>{v}</td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {!recent && (
        <Pager offset={offset} set={set} more={(data?.length || 0) > 50} />
      )}
    </div>
  );
}
