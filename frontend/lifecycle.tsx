import { useState } from "react";
import { Badge, api, Packet, path, stamp, pretty, useSession } from "./lib";
export type Observation = {
  state: string;
  head: string;
  review: string;
  ci: string;
  deployment: string;
  environment: string;
  checked: string;
  invalidated: boolean;
  gaps: string[];
  votes: Record<string, string>;
  comments: { anchor: string; author: string; kind: string }[];
  target?: string;
  merge?: string;
  verification?: { reference: string; at: string };
};
export default function Lifecycle({ packet }: { packet: Packet }) {
  const s = packet.lifecycle,
    { allowed, refresh } = useSession();
  const [busy, set] = useState(false),
    [message, say] = useState(""),
    [publisher, choose] = useState(false),
    [ref, write] = useState("");
  async function sync(verify = false) {
    set(true);
    say("");
    try {
      await api(path(packet) + "/lifecycle", {
        publisher,
        ...(verify ? { verified_target: s?.target, evidence: ref } : {}),
      });
      say("GitHub status saved.");
    } catch (e) {
      say((e as Error).message);
    } finally {
      set(false);
      refresh();
    }
  }
  return (
    <section className="panel" aria-label="Pull request lifecycle">
      <div className="row">
        <h3>Pull request #{packet.url?.split("/").pop()}</h3>
        <Badge
          value={
            s?.verification
              ? "verified"
              : s?.invalidated
                ? "invalidated"
                : s?.state || "unchecked"
          }
        />
      </div>
      {s ? (
        <>
          <p>
            Last checked {stamp(s.checked)} · Head{" "}
            <code>{s.head.slice(0, 12)}</code>
          </p>
          {s.invalidated && (
            <p role="alert">
              Approval invalidated. Submit the changed patch for a new review.
            </p>
          )}
          <div className="row">
            <span>Review · {pretty(s.review)}</span>
            <span>CI · {pretty(s.ci)}</span>
            <span>
              {s.environment} · {pretty(s.deployment)}
            </span>
          </div>
          {s.gaps.length > 0 && (
            <p>Incomplete GitHub data · {s.gaps.join(", ")}</p>
          )}
          {Object.entries(s.votes).map(([author, vote]) => (
            <p key={author}>
              {author} · {pretty(vote)}
            </p>
          ))}
          {s.comments.map((c) => (
            <p key={c.anchor}>
              <a
                href={packet.url + "#" + c.anchor}
                target="_blank"
                rel="noreferrer"
              >
                {c.author} · {pretty(c.kind)} comment ↗
              </a>
            </p>
          ))}
          {s.merge && (
            <p>
              Merge <code>{s.merge}</code>
            </p>
          )}
          {s.verification ? (
            <p>
              Checkout verified · {s.verification.reference} ·{" "}
              {stamp(s.verification.at)}
            </p>
          ) : (
            <p>
              Resolution pending · Requires an unchanged approved revision,
              GitHub review approval, clear CI, successful deployment and
              checkout retest.
            </p>
          )}
        </>
      ) : (
        <p>No GitHub observations yet.</p>
      )}
      {allowed("approver") && (
        <>
          <label>
            <input
              type="checkbox"
              checked={publisher}
              onChange={(e) => choose(e.target.checked)}
            />{" "}
            Use publishing credential for read-only checks
          </label>
          <button disabled={busy} onClick={() => sync()}>
            Refresh GitHub
          </button>
          {s?.target && !s.verification && (
            <div>
              <input
                placeholder="Retest record ID"
                value={ref}
                onChange={(e) => write(e.target.value)}
              />
              <button
                disabled={busy || !/^[\w-]{1,48}$/.test(ref)}
                onClick={() => sync(true)}
              >
                Confirm checkout passed after deployment
              </button>
            </div>
          )}
        </>
      )}
      {message && <p role="status">{message}</p>}
    </section>
  );
}
