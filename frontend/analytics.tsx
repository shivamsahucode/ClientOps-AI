import { useState } from "react";
import { Download, Printer } from "lucide-react";
import { useData, useSession, State } from "./lib";

type Rate = { hits: number; count: number };
type Report = {
  since: string;
  until: string;
  volume: {
    total: number;
    resolved: number;
    mttr: number | null;
    ai: number;
    abstained: number;
  };
  runs: { average: number | null; count: number; cases: number };
  accuracy: Rate;
  approval: Rate;
  patches: Rate;
  daily: { day: string; total: number; resolved: number }[];
  teams: {
    team: string;
    total: number;
    resolved: number;
    acknowledged: number;
    overdue: number;
    seconds: number | null;
  }[];
  services: {
    application: string;
    environment: string;
    service: string;
    healthy: number;
    traces: number;
  }[];
  recurring: {
    application: string;
    environment: string;
    service: string;
    source: string;
    signature: string;
    incidents: number;
    occurrences: number;
  }[];
};
type Cells = (string | number)[];
const pct = (n: number, total: number) =>
  total ? ((100 * n) / total).toFixed(1) + "%" : "No data";
function duration(seconds: number | null) {
  if (seconds === null) return "No data";
  const [unit, factor] =
    seconds >= 86400
      ? (["d", 86400] as const)
      : seconds >= 3600
        ? (["h", 3600] as const)
        : seconds >= 60
          ? (["min", 60] as const)
          : (["s", 1] as const);
  return (seconds / factor).toFixed(2) + " " + unit;
}
function csv(rows: Cells[], days: number) {
  const quote = (cell: string | number) => {
    let s = String(cell);
    if (typeof cell === "string" && /^[\s\u0000-\u001f]*[=+@-]/.test(s))
      s = "'" + s;
    return '"' + s.replaceAll('"', '""') + '"';
  };
  const blob = new Blob(
    ["\ufeff" + rows.map((r) => r.map(quote).join(",")).join("\r\n")],
    { type: "text/csv;charset=utf-8" },
  );
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "clientops-" + days + "-days.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function Trend({ daily }: { daily: Report["daily"] }) {
  const max = Math.max(1, ...daily.map((d) => d.total));
  return (
    <div className="panel trend30">
      <div className="row">
        <h2>Incident volume</h2>
        <small>
          Created by UTC day · Peak{" "}
          {max === 1 && !daily.some((d) => d.total) ? 0 : max}
        </small>
      </div>
      <div
        className="bars30"
        role="img"
        aria-label="Daily intake and resolved cases"
      >
        {daily.map((d) => (
          <div
            key={d.day}
            title={
              d.day +
              " · " +
              d.total +
              " created · " +
              d.resolved +
              " now resolved"
            }
          >
            <svg viewBox="0 0 10 100" preserveAspectRatio="none">
              <rect
                width="10"
                y={100 - (100 * d.total) / max}
                height={(100 * d.total) / max}
                fill="#6655d8"
              />
              <rect
                width="10"
                y={100 - (100 * d.resolved) / max}
                height={(100 * d.resolved) / max}
                fill="#0a927c"
              />
            </svg>
          </div>
        ))}
      </div>
      <div className="row">
        <small>{daily[0].day}</small>
        <small>
          <b>●</b> Open　<strong>●</strong> Resolved
        </small>
        <small>{daily[daily.length - 1].day}</small>
      </div>
    </div>
  );
}
function Grid({
  title,
  description,
  head,
  rows,
}: {
  title: string;
  description: string;
  head: string[];
  rows: Cells[];
}) {
  return (
    <section className="panel breakdown30">
      <h2>{title}</h2>
      <p>{description}</p>
      {rows.length ? (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {head.map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i}>
                  {r.map((cell, j) => (
                    <td key={j}>{cell}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p>No matching records in this period.</p>
      )}
    </section>
  );
}
export default function Analytics({ version }: { version: number }) {
  const { allowed, snapshot } = useSession(),
    access = allowed("admin", "auditor");
  const [days, choose] = useState(30),
    [minutes, setMinutes] = useState(""),
    [cost, setCost] = useState("");
  const { data: d, error } = useData<Report>(
    access ? "/dashboard/analytics?days=" + days : "",
    version,
  );
  if (!access)
    return <State empty="Analytics requires an administrator or auditor." />;
  if (!d) return <State error={error} />;
  const v = d.volume,
    r = d.runs;
  const metrics: Cells[] = [
    ["Total incidents", v.total, "Created in period"],
    ["Open incidents", v.total - v.resolved, "Includes unresolved reviews"],
    ["Resolved incidents", v.resolved, "Closed or verified"],
    [
      "Mean time to resolution",
      duration(v.mttr),
      v.resolved + " resolved incidents",
    ],
    [
      "Average investigation",
      duration(r.average),
      r.count + " completed workflow runs",
    ],
    ...(
      [
        ["Root-cause accuracy", d.accuracy, "human labels"],
        ["AI abstention", { hits: v.abstained, count: v.ai }, "alert outcomes"],
        ["Patch success", d.patches, "saved candidates"],
        ["Human approval", d.approval, "decisions"],
      ] as [string, Rate, string][]
    ).map(([name, x, unit]) => [
      name,
      pct(x.hits, x.count),
      x.hits +
        " / " +
        x.count +
        " " +
        (x.count === 1 ? unit.slice(0, -1) : unit),
    ]),
  ];
  const tables = [
    {
      title: "Team performance",
      description:
        "Current alert team. Late counts missed acknowledgment deadlines, including unresolved alerts past due.",
      head: [
        "Team",
        "Alerts",
        "Acknowledged",
        "Late",
        "Resolved",
        "Mean resolution",
      ],
      rows: d.teams.map((t) => [
        t.team,
        t.total,
        t.acknowledged,
        t.overdue,
        t.resolved,
        duration(t.seconds),
      ]),
    },
    {
      title: "Recurring incidents",
      description:
        "Repeated alert fingerprints within an application, environment and source. Occurrences include grouped events.",
      head: [
        "Application",
        "Environment",
        "Service",
        "Source",
        "Fingerprint",
        "Incidents",
        "Occurrences",
      ],
      rows: d.recurring.map((a) => [
        a.application,
        a.environment,
        a.service,
        a.source,
        a.signature,
        a.incidents,
        a.occurrences,
      ]),
    },
    {
      title: "Service reliability",
      description:
        "Share of retained traces with no failed spans for the service. Trace coverage varies. This measures sampled success, not uptime.",
      head: [
        "Application",
        "Environment",
        "Service",
        "Healthy",
        "Traces",
        "Success",
      ],
      rows: d.services.map((s) => [
        s.application,
        s.environment,
        s.service,
        s.healthy,
        s.traces,
        pct(s.healthy, s.traces),
      ]),
    },
  ];
  const org = snapshot.organization?.name || snapshot.tenant;
  const valid = (s: string) =>
    s !== "" && Number.isFinite(+s) && +s >= 0 && +s <= 1000000;
  const hours = valid(minutes)
    ? ((+minutes * r.cases) / 60).toFixed(2)
    : "Not estimated";
  const infra = valid(cost)
    ? "INR " + (+cost * days).toFixed(2)
    : "Not estimated";
  const estimates: Cells[] = [
    [
      "Engineering hours saved",
      hours,
      valid(minutes)
        ? minutes + " net minutes saved × " + r.cases + " reviewed cases / 60"
        : "Enter net minutes per reviewed case",
    ],
    [
      "Infrastructure cost",
      infra,
      valid(cost)
        ? cost + " INR per day × " + days + " calendar days"
        : "Enter daily infrastructure allocation",
    ],
  ];
  const period =
    d.since.slice(0, 10) +
    " to " +
    d.until.slice(0, 16).replace("T", " ") +
    " UTC";
  const definitions =
    "Root-cause accuracy uses the latest human label per case. AI abstention counts insufficient evidence or evidence-only outcomes among completed alert agent responses. Patch success means a passing saved checkout regression or verified dynamic candidate. Approval includes revision requests in the denominator and excludes escalations.";
  function exportCSV() {
    if (!d) return;
    const rows: Cells[] = [
      ["ClientOps", org, period],
      ["Section", "Metric", "Value", "Basis"],
      ...metrics.map((m) => ["Performance", ...m]),
      ...estimates.map((m) => ["Estimate", ...m]),
      ["Definitions", definitions],
      ["Daily", "Day (UTC)", "Created", "Resolved"],
      ...d.daily.map((x) => ["Daily", x.day, x.total, x.resolved]),
    ];
    for (const t of tables)
      rows.push(
        [t.title, ...t.head],
        ...t.rows.map((row) => [t.title, ...row]),
      );
    csv(rows, days);
  }
  return (
    <section className="report30" aria-label="Management report">
      <div className="row tools30">
        <div>
          <h2>{org}</h2>
          <p>{period}</p>
        </div>
        <div className="tools noPrint30">
          <select
            value={days}
            aria-label="Reporting period"
            onChange={(e) => choose(Number(e.target.value))}
          >
            {[7, 30, 90].map((n) => (
              <option key={n} value={n}>
                Last {n} days
              </option>
            ))}
          </select>
          <button onClick={exportCSV}>
            <Download />
            Export CSV
          </button>
          <button className="primary" onClick={() => window.print()}>
            <Printer />
            Save as PDF
          </button>
        </div>
      </div>
      <div className="cards30">
        {metrics.map(([name, value, note]) => (
          <div key={name}>
            <small>{name}</small>
            <strong>{value}</strong>
            <small>{note}</small>
          </div>
        ))}
      </div>
      <Trend daily={d.daily} />
      <section className="panel estimate30">
        <h2>Engineering time and infrastructure</h2>
        <p>
          Scenario estimates based on your inputs. The current UTC day counts as
          a full day.
        </p>
        <div className="estimateGrid30">
          {estimates.map(([key, value, note], i) => (
            <div key={key}>
              <label className="noPrint30">
                {i
                  ? "Daily infrastructure cost (INR)"
                  : "Net minutes saved per reviewed case"}
                <input
                  type="number"
                  min={0}
                  max={1000000}
                  step="any"
                  placeholder="Enter assumption"
                  value={i ? cost : minutes}
                  onChange={(e) => (i ? setCost : setMinutes)(e.target.value)}
                />
              </label>
              <small>{key}</small>
              <strong>{value}</strong>
              <small>{note}</small>
            </div>
          ))}
        </div>
      </section>
      <p className="notes30">{definitions}</p>
      {tables.map((t) => (
        <Grid key={t.title} {...t} />
      ))}
    </section>
  );
}
