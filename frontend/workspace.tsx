import { Learning } from "./learning";
import { useState, useEffect } from "react";
import {
  Activity,
  GitBranch,
  ScanSearch,
  MessageSquareText,
  ArrowRight,
} from "lucide-react";
import {
  api,
  useData,
  useSession,
  Agent,
  Incident,
  QA,
  Packet,
  State,
  Badge,
  Timeline,
  EvidenceList,
  code,
  pretty,
  ms,
} from "./lib";
import { AlertView } from "./alerts";
import { Verification } from "./reviews";
export default function Workspace({
  id,
  version,
}: {
  id: string;
  version: number;
}) {
  const { allowed, refresh, temporal, snapshot, poll } = useSession(),
    [tab, select] = useState("Timeline"),
    [pending, wait] = useState(""),
    [busy, set] = useState(""),
    [error, fail] = useState(""),
    [report, save] = useState<QA>();
  const base = "/incidents/" + id;
  const incident = useData<Incident>(
      base,
      version,
      pending ? 2000 : poll ? 30000 : 0,
    ),
    c = incident.data,
    r = c?.result;
  useEffect(() => {
    if (!c) return;
    if (c.status === "running") wait("running");
    else if (pending && (pending === "running" || pending === c.run_id)) {
      wait("");
      refresh();
    }
  }, [c]);
  const runs = useData<Agent[]>(
    "/dashboard/agents?case=" + id,
    version,
    pending ? 2000 : poll ? 30000 : 0,
  );
  const patch = c?.timeline.findLast((e) => e.stage === "candidate_verified")
    ?.detail.patch_id;
  const review = useData<Packet>(
    patch && allowed("admin", "auditor", "reviewer", "approver")
      ? base + "/patches/" + patch
      : "",
    version,
  );
  const q = report || review.data?.verification;
  if (!c) return <State error={incident.error} />;
  if (c.scenario === "alert")
    return (
      <>
        <AlertView incident={c} version={version} />
        <Learning key={id} id={id} version={version} />
      </>
    );
  const can = allowed("admin", "investigator"),
    signals = r?.evidence.map((e) => e.signal) || [];
  const eligible =
    can &&
    (snapshot.tenant === "north" || snapshot.tenant.startsWith("org_")) &&
    r?.review.verdict === "checkout_failure" &&
    signals.includes("github_code") &&
    signals.some((s) =>
      ["span_invalid_quote", "span_duplicate_charge"].includes(s),
    );
  async function run(action: string) {
    set(action);
    fail("");
    try {
      if (action === "remediation") {
        save(await api<QA>(base + "/" + action, {}));
        select("Tests");
      } else {
        const result = await api<Incident>(base + "/" + action, {});
        if (result.status === "accepted") wait(result.run_id!);
      }
      refresh();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      set("");
    }
  }
  function node(name: string, Icon: typeof Activity) {
    const a = runs.data?.find(
      (a) => a.agent === name && a.run_id === c?.run_id,
    );
    return (
      <div className="node">
        <Icon />
        <strong>{name}</strong>
        <Badge
          value={
            a?.status ||
            (c?.status === "new" || pending ? "waiting" : "unrecorded")
          }
        />
        {a && ms(a.duration)}
      </div>
    );
  }
  return (
    <>
      <section className="panel">
        <div className="row">
          <div>
            <a href="#incidents">{code(id)}</a>{" "}
            <Badge
              value={pending && c.status !== "running" ? "queued" : c.status}
            />
          </div>
          {can && !pending && ["new", "failed"].includes(c.status) && (
            <button
              className="primary"
              disabled={!!busy}
              onClick={() => run("investigate")}
            >
              Start investigation
            </button>
          )}
          {can && temporal && c.status === "running" && (
            <button disabled={!!busy} onClick={() => run("cancel")}>
              Cancel run
            </button>
          )}
          {eligible && !q && (
            <button
              className="primary"
              disabled={!!busy}
              onClick={() => run("remediation")}
            >
              {busy
                ? "Working…"
                : patch
                  ? "Load verified patch"
                  : "Generate & verify patch"}
            </button>
          )}
        </div>
        <h2>{c.ticket}</h2>
        <code>
          {c.scenario} · {id}
        </code>
        {error && <p role="alert">{error}</p>}
      </section>
      <Learning key={id} id={id} version={version} />
      <div className="split">
        <section className="panel">
          <h2>Investigation graph</h2>
          <p>Agent activity · latest attempt per agent</p>
          {pending && <p role="status">Following the active workflow…</p>}
          {runs.error ? (
            <State error={runs.error} />
          ) : (
            <div className="graph">
              <div>
                {node("diagnostics", Activity)}
                {node("changes", GitBranch)}
              </div>
              <ArrowRight />
              {node("critic", ScanSearch)}
              <ArrowRight />
              {node("communication", MessageSquareText)}
            </div>
          )}
        </section>
        <section className="panel">
          <h2>Root cause</h2>
          {r ? (
            <>
              <h3>{pretty(r.review.verdict)}</h3>
              <p>{r.review.reason}</p>
              <strong>Next check</strong>
              <p>{r.review.next_check}</p>
              <button
                onClick={() => {
                  select("Evidence");
                  document
                    .querySelector(".tabs")
                    ?.scrollIntoView({ block: "start" });
                }}
              >
                {r.evidence.length} evidence records
              </button>
            </>
          ) : (
            <State empty="Awaiting review" />
          )}
        </section>
      </div>
      <section className="panel">
        <div className="tabs">
          {[
            "Timeline",
            "Evidence",
            "Code diff",
            "Tests",
            "Approval",
            "Report",
          ].map((t) => (
            <button key={t} aria-pressed={t === tab} onClick={() => select(t)}>
              {t}
            </button>
          ))}
        </div>
        {tab === "Timeline" ? (
          <Timeline rows={c.timeline} />
        ) : tab === "Evidence" ? (
          <EvidenceList
            rows={r?.evidence || []}
            cited={r?.review.evidence_ids}
          />
        ) : tab === "Report" ? (
          r ? (
            <>
              <p>{r.report.internal}</p>
              <h3>Customer draft</h3>
              <p>{r.report.customer_draft}</p>
              <code>
                {ms(r.elapsed_ms)} · {r.a2a_calls} A2A calls · {r.mcp_calls} MCP
                calls
              </code>
            </>
          ) : (
            <State empty="No report available." />
          )
        ) : tab === "Approval" && review.data ? (
          <div className="row">
            <Badge value={review.data.status} />
            <a href={"#reviews/" + id + "/" + patch}>Inspect review →</a>
          </div>
        ) : tab !== "Approval" && q ? (
          <Verification
            q={q}
            diff={tab === "Code diff"}
            tests={tab === "Tests"}
          />
        ) : (
          <State
            error={review.error}
            empty={
              patch
                ? eligible && tab !== "Approval"
                  ? "Load the verified patch above."
                  : "Review access required."
                : "No verified patch for this incident."
            }
          />
        )}
      </section>
    </>
  );
}
