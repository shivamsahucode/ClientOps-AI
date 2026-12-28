import Lifecycle from "./lifecycle";
import { Quality, meetsPolicy } from "./quality";
import { useState } from "react";
import {
  api,
  useSession,
  useData,
  Badge,
  State,
  Pager,
  Timeline,
  EvidenceList,
  Patch,
  Packet,
  QA,
  pretty,
  stamp,
  code,
  path,
  route,
} from "./lib";
export function Verification({
  q,
  diff = true,
  tests = true,
}: {
  q: QA;
  diff?: boolean;
  tests?: boolean;
}) {
  return (
    <>
      {diff && (
        <>
          <h3>Proposed change</h3>
          <p>{q.explanation}</p>
          <pre>
            {q.diff.split("\n").map((line, i) => (
              <span
                key={i}
                className={
                  line.startsWith("+")
                    ? "add"
                    : line.startsWith("-")
                      ? "del"
                      : ""
                }
              >
                {line + "\n"}
              </span>
            ))}
          </pre>
        </>
      )}
      {tests && (
        <>
          <h3>Sandbox reproduction · {pretty(q.test.fault)}</h3>
          <p>Outcome / charges / attempts</p>
          {(
            [
              ["Before", q.before.observed],
              ["After", q.after.observed],
              ["Expected", q.test.expected],
            ] as const
          ).map(([k, v]) => (
            <div className="row entry" key={k}>
              <b>{k}</b>
              {v.join(" / ")}
            </div>
          ))}
          <Quality report={q.qa} digest={q.digest} checkout />
          <h3>QA checks</h3>
          {Object.entries({
            ...q.after.controls,
            dependencies: q.after.dependencies,
          }).map(([k, v]) => (
            <div key={k} className="row entry">
              {pretty(k)}
              <Badge value={v ? "passed" : "failed"} />
            </div>
          ))}
          <p>{q.static_checks.join(" · ")}</p>
          <code>{q.image}</code>
        </>
      )}
    </>
  );
}
export default function Reviews({
  drafts,
  id,
  patch,
  version,
}: {
  drafts: boolean;
  id?: string;
  patch?: string;
  version: number;
}) {
  const { snapshot, allowed, refresh } = useSession(),
    [offset, set] = useState(0),
    [note, write] = useState(""),
    [busy, lock] = useState(false),
    [message, say] = useState("");
  const access =
    (snapshot.tenant === "north" || snapshot.tenant.startsWith("org_")) &&
    allowed("approver", "reviewer", "admin", "auditor");
  const detail =
    id &&
    patch &&
    /^[a-f0-9-]{32,36}$/.test(id) &&
    /^[a-f0-9-]{32,36}$/.test(patch);
  const queue = useData<{ items: Patch[] }>(
    access && !detail ? "/reviews?offset=" + offset + "&drafts=" + drafts : "",
    version,
  );
  const { data: d, error } = useData<Packet>(
    access && detail ? "/incidents/" + id + "/patches/" + patch : "",
    version,
  );
  if (!access)
    return (
      <State empty="Patch reviews require a reviewer, approver, auditor or administrator in an enabled workspace." />
    );
  if (!detail)
    return (
      <section className="panel">
        {!queue.data?.items.length ? (
          <State
            error={queue.error}
            empty={queue.data ? "No records on this page." : undefined}
          />
        ) : (
          queue.data.items.map((p) => (
            <a
              className="entry row"
              key={p.binding.patch_id}
              href={
                "#" +
                (drafts ? "prs" : "reviews") +
                "/" +
                p.case_id +
                "/" +
                p.binding.patch_id
              }
            >
              <div>
                {code(p.case_id)} · {p.binding.repository}
                <p>
                  {stamp(p.created_at)} · {p.binding.base_revision.slice(0, 8)}
                </p>
              </div>
              <Badge
                value={
                  p.lifecycle?.invalidated
                    ? "invalidated"
                    : p.lifecycle?.verification
                      ? "verified"
                      : p.lifecycle?.state || p.status
                }
              />
            </a>
          ))
        )}
        <Pager
          offset={offset}
          set={set}
          more={queue.data?.items.length === 50}
        />
      </section>
    );
  if (!d) return <State error={error} />;
  const b = d.binding,
    q = d.verification,
    approver = allowed("approver"),
    pending = ["pending", "escalated"].includes(d.status);
  async function act(decision: string) {
    if (!d || busy) return;
    const retry = decision === "retry",
      publish = retry || decision === "approved";
    if (!publish && !note.trim()) return say("Enter a review note first.");
    if (
      publish &&
      !confirm(
        "Create a branch and draft PR in " +
          b.repository +
          " at " +
          b.base_revision +
          " for patch " +
          b.digest +
          "? This may trigger billable CI.",
      )
    )
      return;
    lock(true);
    try {
      const next = await api<Patch>(
        path(d) + (retry ? "/draft" : "/decision"),
        retry ? b : { binding: b, decision, note: note.trim() },
      );
      say(next.publication_error || pretty(next.status));
      write("");
    } catch (e) {
      say((e as Error).message);
    } finally {
      refresh();
      lock(false);
    }
  }
  return (
    <section className="panel">
      <div className="row">
        <a href={drafts ? "#prs" : "#reviews"}>← Back to list</a>
        <Badge value={d.lifecycle?.state || d.status} />
      </div>
      <h3>
        <a href={route(d.case_id)}>{code(d.case_id)}</a> · {d.ticket}
      </h3>
      {d.url && <Lifecycle key={b.patch_id} packet={d} />}
      <p>
        {d.review.reason} {d.review.next_check}
      </p>
      <div className="notice">
        {q.sensitive_change
          ? "High risk · Verify payment idempotency and reconciliation."
          : "Moderate risk · Check fee units and backward compatibility."}
      </div>
      <h3>{b.repository} → main</h3>
      <code>
        Base {b.base_revision}
        <br />
        Patch {b.patch_id}
        <br />
        SHA-256 {b.digest}
      </code>
      <EvidenceList
        rows={d.evidence.filter((e) => q.evidence_ids.includes(e.id))}
      />
      <Verification q={q} />
      <h3>Review history</h3>
      <Timeline rows={d.audit} />
      {d.url && (
        <a href={d.url} rel="noreferrer" target="_blank">
          View pull request on GitHub ↗
        </a>
      )}
      {pending &&
        (approver || (allowed("reviewer") && d.status === "pending")) && (
          <label>
            Review note
            <textarea
              maxLength={800}
              value={note}
              onChange={(e) => write(e.target.value)}
            />
          </label>
        )}
      <div className="tools">
        {(approver && pending
          ? ["approved", "rejected", "revision_requested"]
          : []
        )
          .concat(
            d.status === "pending" && allowed("reviewer", "approver")
              ? ["escalated"]
              : [],
            approver && d.status === "approved" ? ["retry"] : [],
          )
          .map((a) => (
            <button
              disabled={
                busy ||
                (["approved", "retry"].includes(a) &&
                  !meetsPolicy(q.qa, b.digest))
              }
              key={a}
              onClick={() => act(a)}
            >
              {
                (
                  {
                    approved: "Approve & create draft PR",
                    rejected: "Reject",
                    revision_requested: "Request revision",
                    escalated: "Escalate",
                    retry: "Retry draft PR",
                  } as Record<string, string>
                )[a]
              }
            </button>
          ))}
      </div>
      <p role="status">{message}</p>
    </section>
  );
}
