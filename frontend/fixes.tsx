import { Quality, QualityReport, meetsPolicy } from "./quality";
import { useState } from "react";
import { api, route, stamp, useSession } from "./lib";

type Candidate = {
  qa?: QualityReport;
  diff: string;
  digest: string;
  verified: boolean;
  explanation: string;
  risk: string;
  regression: string;
  suite: string;
};
type Review = {
  id: string;
  ticket: string;
  case_id: string;
  created_at: string;
  decision?: { decision: string; digest: string };
  report: {
    reason?: string;
    model?: string;
    status: string;
    path: string;
    function: string;
    baseline: string;
    existing: string;
    candidates: Candidate[];
  };
};
type Context = {
  revision: string | null;
  alerts: { case_id: string; ticket: string }[];
  reviews: Review[];
};
export default function Fixes({ path, repo }: { path: string; repo: string }) {
  const { allowed } = useSession();
  const [data, setData] = useState<Context>();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  async function send(action = "", body: Record<string, string> = {}) {
    if (busy) return;
    setBusy(action || "load");
    setError("");
    try {
      if (action)
        await api(path + "/" + action, {
          repository: repo,
          revision: data?.revision,
          ...body,
        });
      setData(await api<Context>(path, { repository: repo }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  return (
    <details
      className="code-search fixes"
      onToggle={(e) => {
        if (e.currentTarget.open) void send();
      }}
    >
      <summary>AI fixes and review</summary>
      {error && <p role="alert">{error}</p>}
      {busy && (
        <p role="status">
          {busy === "generate"
            ? "Generating alternatives locally and testing in Docker. This can take several minutes…"
            : "Checking review status…"}
        </p>
      )}
      {data && !data.revision && <p>Index this repository first.</p>}
      {data?.revision && (
        <>
          <div className="row">
            <code>{data.revision.slice(0, 12)}</code>
            <button disabled={!!busy} onClick={() => void send()}>
              Refresh proposals
            </button>
          </div>
          {allowed("admin") && (
            <>
              <p>
                For Python functions with one numeric return expression. Include
                the function name and expected behavior in the service alert.
                The local model sees the ticket and function only.
              </p>
              {data.alerts.length ? (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void send("generate", {
                      incident: String(
                        new FormData(e.currentTarget).get("incident"),
                      ),
                    });
                  }}
                >
                  <label>
                    Open service alert
                    <select required name="incident">
                      {data.alerts.map((a) => (
                        <option key={a.case_id} value={a.case_id}>
                          {a.ticket}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button disabled={!!busy} className="primary">
                    Generate and test fixes
                  </button>
                </form>
              ) : (
                <p>No open alerts match this service.</p>
              )}
            </>
          )}
          <p>
            Review only. Decisions never change the repository or publish a pull
            request.
          </p>
          {data.reviews.map((r) => (
            <section key={r.id} aria-label="Fix comparison">
              <a href={route(r.case_id)}>{r.ticket}</a>
              <p>
                {stamp(r.created_at)} ·{" "}
                <strong>
                  {r.decision?.decision ??
                    (r.report.status === "pending"
                      ? r.report.candidates.some(
                          (c) => c.verified && meetsPolicy(c.qa, c.digest),
                        )
                        ? "Awaiting independent approval"
                        : "QA refresh required"
                      : "Escalated for manual review")}
                </strong>
              </p>
              {r.report.reason && <p>{r.report.reason}</p>}
              {r.report.model && (
                <>
                  <p>
                    {r.report.model} · {r.report.path} · {r.report.function}
                  </p>
                  <p>
                    Before · regression {r.report.baseline} · existing suite{" "}
                    {r.report.existing}
                  </p>
                </>
              )}
              {r.report.candidates.map((c, i) => (
                <article key={c.digest}>
                  <h4>
                    Candidate {i + 1} ·{" "}
                    {c.verified && meetsPolicy(c.qa, c.digest)
                      ? "Verified"
                      : "Blocked"}{" "}
                    · {c.risk} risk
                  </h4>
                  <p>{c.explanation}</p>
                  <p>
                    After · regression {c.regression} · suite {c.suite}
                  </p>
                  <Quality report={c.qa} digest={c.digest} />
                  <pre>{c.diff}</pre>
                  <small>SHA-256 · {c.digest}</small>
                  {r.decision?.digest === c.digest && (
                    <p>Decision · {r.decision.decision}</p>
                  )}
                  {!r.decision &&
                    c.verified &&
                    meetsPolicy(c.qa, c.digest) &&
                    allowed("approver", "reviewer") && (
                      <div className="tools">
                        {(allowed("approver")
                          ? ["approved", "rejected", "escalated"]
                          : ["escalated"]
                        ).map((decision) => (
                          <button
                            key={decision}
                            disabled={!!busy}
                            onClick={() => {
                              if (
                                confirm(
                                  "Record " +
                                    decision +
                                    " for candidate " +
                                    (i + 1) +
                                    " at " +
                                    data.revision?.slice(0, 12) +
                                    "? This closes the comparison.",
                                )
                              )
                                void send("review", {
                                  incident: r.case_id,
                                  proposal: r.id,
                                  digest: c.digest,
                                  decision,
                                });
                            }}
                          >
                            {decision === "approved"
                              ? "Approve candidate"
                              : decision === "rejected"
                                ? "Reject comparison"
                                : "Escalate"}
                          </button>
                        ))}
                      </div>
                    )}
                </article>
              ))}
            </section>
          ))}
        </>
      )}
    </details>
  );
}
