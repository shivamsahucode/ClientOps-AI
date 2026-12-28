import { useState } from "react";
import { api, useData } from "./lib";
type Report = {
  package: string;
  version: string;
  repo: string;
  revision: string;
  status?: string;
  started?: string;
  reason?: string;
  model?: string;
  example?: string;
  requirement?: string;
  probes?: number;
  held_out?: number;
  diff?: string;
  patch_id?: string;
  attempts?: string[];
  runs?: { label: string; status: string; ms: number }[];
};
const labels: Record<string, string> = {
  starting: "Starting",
  checking: "Testing original",
  generating: "Generating and testing",
  pending_review: "Checks passed · Needs review",
  no_failure: "No failure observed",
  escalated: "Escalated",
  inconclusive: "Inconclusive",
  interrupted: "Interrupted",
};
export default function RepairLab() {
  const [version, refresh] = useState(0),
    [selected, choose] = useState("ms"),
    [error, fail] = useState(""),
    [busy, set] = useState(false);
  const { data, error: readError } = useData<{
    reports: Report[];
    active: string | null;
  }>("/repair-lab", version, 4000);
  const item = data?.reports.find((r) => r.package === selected);
  async function run() {
    set(true);
    fail("");
    try {
      await api("/repair-lab", { package: selected });
      refresh((v) => v + 1);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      set(false);
    }
  }
  return (
    <section className="panel lab36" aria-label="Autonomous repair lab">
      <h2>Autonomous repair lab</h2>
      <p>
        Compare published JavaScript releases against independent properties.
        Only a reproduced failure goes to local Ollama. Each check runs in a
        fresh offline Docker container.
      </p>
      {readError && (
        <p role="alert">
          Lab unavailable. Prepare pinned sources and restart the local API.
        </p>
      )}
      {data && item && (
        <>
          <div className="row">
            <label>
              Package release{" "}
              <select
                value={selected}
                onChange={(e) => {
                  choose(e.target.value);
                  fail("");
                }}
              >
                {data.reports.map((r) => (
                  <option key={r.package} value={r.package}>
                    {r.repo.split("/")[1]} {r.version}
                  </option>
                ))}
              </select>
            </label>
            <button
              disabled={busy || !!data.active}
              className="primary"
              onClick={run}
            >
              Run experiment
            </button>
            <a
              href={
                "https://github.com/" + item.repo + "/tree/" + item.revision
              }
              target="_blank"
              rel="noreferrer"
            >
              View source revision ↗
            </a>
          </div>
          {data.active && (
            <p role="status">
              Running {data.active}. You can leave this page while it works.
            </p>
          )}
          {error && <p role="alert">{error}</p>}
          <h3>{item.status ? labels[item.status] : "Ready to test"}</h3>
          {item.started && (
            <small>
              {new Date(item.started).toLocaleString()} ·{" "}
              {item.model || "Offline checks"}
            </small>
          )}
          {item.reason && <p>{item.reason}</p>}
          {item.probes && (
            <p>
              {item.probes} discovery inputs · {item.held_out} held-out inputs ·{" "}
              {item.runs?.length} sandbox runs
            </p>
          )}
          {item.example && (
            <p>
              Isolated input <code>{item.example}</code> · {item.requirement}
            </p>
          )}
          {item.attempts?.map((a, i) => (
            <p key={i}>
              Proposal {i + 1} · {a}
            </p>
          ))}
          {item.diff && (
            <>
              <h3>Candidate diff</h3>
              <p>
                Generated locally. Inspect the changed lines and test results
                before using this candidate.
              </p>
              <pre>{item.diff}</pre>
              {item.status === "pending_review" && (
                <a
                  download={selected + ".patch"}
                  href={
                    "data:text/plain;charset=utf-8," +
                    encodeURIComponent(item.diff)
                  }
                >
                  Download candidate for review
                </a>
              )}
              <p>
                Patch ID · <code>{item.patch_id}</code>
              </p>
            </>
          )}
          {item.runs?.length ? <h3>Sandbox history</h3> : null}
          {item.runs?.map((r, i) => (
            <div className="row entry" key={i}>
              <b>{r.label}</b>
              <span>
                {r.status.replaceAll("_", " ")} · {r.ms} ms
              </span>
            </div>
          ))}
          <p>
            Only the latest report per package is saved locally. No changes are
            applied to installed packages, pushed or merged.
          </p>
        </>
      )}
    </section>
  );
}
