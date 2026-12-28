import { useState } from "react";
import { api, stamp } from "./lib";

type Outcome = {
  status: string;
  runtime: string;
  files: number;
  revision: string;
  finished: string;
  duration_ms: number;
  image: string;
  cleaned: boolean;
};
const statuses: Record<string, string> = {
  passed: "Passed",
  setup_failed: "Dependency or build failure",
  tests_failed: "Test command failed",
  no_tests: "No tests discovered",
  timed_out: "Timed out",
  resource_limit: "Resource limit or forced stop",
};
type Report = {
  sandbox_results?: Record<string, Outcome>;
  revision: string | null;
  indexed_at: string;
  files: number;
  directories: number;
  languages: Record<string, number>;
  total: number;
  results: {
    path: string;
    language: string;
    hits: { kind: string; label: string; line: number | null }[];
    more: number;
  }[];
};
type Update = {
  changed: number;
  reused: number;
  removed: number;
  skipped: number;
};

export default function CodeSearch({
  path,
  repo,
  admin,
}: {
  path: string;
  repo: string;
  admin: boolean;
}) {
  const [report, setReport] = useState<Report>();
  const [stats, setStats] = useState<Update>();
  const [query, setQuery] = useState("");
  const [term, setTerm] = useState("");
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false);
  const [runtime, setRuntime] = useState("python");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  async function runTests() {
    if (!report?.revision || busy) return;
    setRunning(true);
    setBusy(true);
    setError("");
    try {
      const outcome = await api<Outcome>(path + "/sandbox", {
        repository: repo,
        revision: report.revision,
        runtime,
      });
      setReport({
        ...report,
        sandbox_results: { ...report.sandbox_results, [runtime]: outcome },
      });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setRunning(false);
      setBusy(false);
    }
  }
  async function load(q: string, start = 0, refresh = false) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      if (refresh) {
        setStats(await api<Update>(path + "/refresh", { repository: repo }));
      }
      setReport(
        await api<Report>(path + "/search", {
          repository: repo,
          query: q,
          offset: start,
        }),
      );
      setTerm(q);
      setOffset(start);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <details
      className="code-search"
      onToggle={(e) => {
        if (e.currentTarget.open && !report) void load("");
      }}
    >
      <summary>Explore code</summary>
      {admin && (
        <button
          type="button"
          disabled={busy}
          onClick={() => void load(query, 0, true)}
        >
          {report?.revision ? "Refresh index" : "Index repository"}
        </button>
      )}
      {busy && (
        <p role="status">
          {running
            ? "Starting disposable sandbox and running tests…"
            : "Reading repository…"}
        </p>
      )}
      {error && <p role="alert">{error}</p>}
      {stats && (
        <p role="status">
          {stats.changed} changed · {stats.reused} reused · {stats.removed}{" "}
          removed · {stats.skipped} skipped
        </p>
      )}
      {report &&
        (report.revision ? (
          <>
            <p>
              <code title={report.revision}>
                {report.revision.slice(0, 12)}
              </code>{" "}
              · {stamp(report.indexed_at)}
            </p>
            <p>
              {report.files} files · {report.directories} directories
            </p>
            <p>
              {Object.entries(report.languages)
                .map(([l, n]) => l + " " + n)
                .join(" · ")}
            </p>
            <section aria-label="Repository sandbox" className="repo-run">
              <h3>Disposable sandbox</h3>
              <p>Offline · 1 CPU · 512 MiB · 25 s test budget</p>
              <p>
                Uses a fresh SQLite database and synthetic inventory. Only
                committed files run. Results describe the test command, not the
                safety of the code.
              </p>
              {admin && (
                <div className="tools">
                  <select
                    aria-label="Test runtime"
                    disabled={busy}
                    value={runtime}
                    onChange={(e) => setRuntime(e.target.value)}
                  >
                    <option value="python">Python · unittest</option>
                    <option value="node">Node.js · node:test</option>
                    <option value="java">Java · SandboxTest</option>
                  </select>
                  <button
                    type="button"
                    className="primary"
                    disabled={busy}
                    onClick={() => void runTests()}
                  >
                    Run sandbox
                  </button>
                </div>
              )}
              {Object.values(report.sandbox_results ?? {}).map((result) => (
                <div key={result.runtime} className="run-result">
                  <strong>
                    {result.runtime} · {statuses[result.status]}
                  </strong>
                  <p>
                    {result.files} files ·{" "}
                    {(result.duration_ms / 1000).toFixed(1)} s ·{" "}
                    {result.cleaned
                      ? "Container removed"
                      : "Cleanup unverified"}
                  </p>
                  <small>
                    Commit {result.revision.slice(0, 12)} ·{" "}
                    {stamp(result.finished)}
                  </small>
                </div>
              ))}
            </section>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void load(query);
              }}
            >
              <label>
                Search code
                <input
                  maxLength={120}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Symbol, route, import or file"
                />
              </label>
              <button type="submit" disabled={busy}>
                Search index
              </button>
            </form>
            <p>{report.total} matching files</p>
            {report.results.map((f) => (
              <section key={f.path}>
                <strong>{f.path}</strong> · {f.language}
                {f.hits.map((h, i) => (
                  <div key={i}>
                    <small>
                      {h.kind}
                      {h.line ? " · L" + h.line : ""}
                    </small>{" "}
                    <code>{h.label}</code>
                  </div>
                ))}
                {f.more > 0 && (
                  <p>{f.more} more matches. Narrow your search.</p>
                )}
              </section>
            ))}
            {offset > 0 && (
              <button
                disabled={busy}
                onClick={() => void load(term, offset - 10)}
              >
                Previous files
              </button>
            )}
            {offset + 10 < report.total && (
              <button
                disabled={busy}
                onClick={() => void load(term, offset + 10)}
              >
                Next files
              </button>
            )}
          </>
        ) : (
          <p>
            No index yet. An administrator can index an approved repository.
          </p>
        ))}
    </details>
  );
}
