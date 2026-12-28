import { useState } from "react";
import { api, useData, useSession, route, pretty, State, code } from "./lib";
type Answer = {
  id: string;
  expected: string;
  solution: string;
  reference: string;
  explanation: string;
};
type Memory = {
  version: string;
  snapshot: { prediction?: string; kind: string };
  current?: Answer;
  matches: (Answer & { case: string; score: number })[];
};
const categories = [
  "release_config",
  "shared_dependency",
  "checkout_failure",
  "insufficient_evidence",
];
export function Learning({ id, version }: { id: string; version: number }) {
  const { allowed, refresh } = useSession();
  const url = "/incidents/" + id + "/learning";
  const access = allowed("admin", "investigator");
  const { data: d, error } = useData<Memory>(access ? url : "", version);
  const [correct, set] = useState(true),
    [solution, write] = useState(""),
    [source, reuse] = useState(""),
    [message, say] = useState(""),
    [busy, lock] = useState(false);
  if (!access || (!d && !error)) return null;
  if (!d) return <State error={error} />;
  const prediction = d.snapshot.prediction;
  if (!prediction && !d.matches.length) return null;
  return (
    <section className="panel" aria-label="Incident learning">
      <h2>Incident learning</h2>
      {d.current && (
        <div className="notice">
          Latest human assessment · {pretty(d.current.expected)}
          <p>{d.current.explanation}</p>
          {d.current.reference && (
            <p>
              {d.current.solution} · Retest {d.current.reference}
            </p>
          )}
        </div>
      )}
      {d.matches.length > 0 && (
        <>
          <h3>Similar incidents</h3>
          {d.matches.map((m) => (
            <div className="entry" key={m.id}>
              <div className="row">
                <a href={route(m.case)}>
                  {code(m.case)} · {pretty(m.expected)}
                </a>
                <small>Similarity {m.score}/100</small>
              </div>
              <p>{m.explanation}</p>
              {m.reference && (
                <>
                  <p>
                    {m.solution} · Retest {m.reference}
                  </p>
                  {prediction && (
                    <button
                      onClick={() => {
                        write(m.solution);
                        reuse(m.id);
                        say(
                          "Guidance copied. Retest this incident before saving.",
                        );
                      }}
                    >
                      Reuse solution
                    </button>
                  )}
                </>
              )}
            </div>
          ))}
        </>
      )}
      {prediction && (
        <details>
          <summary>Review diagnosis · {pretty(prediction)}</summary>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const form = e.currentTarget,
                f = new FormData(form);
              lock(true);
              try {
                await api(url, {
                  version: d.version,
                  correct,
                  correction: f.get("correction") || "",
                  explanation: f.get("reason"),
                  solution,
                  reference: f.get("reference"),
                  reused: source || null,
                });
                form.reset();
                set(true);
                write("");
                reuse("");
                say("Feedback saved.");
                refresh();
              } catch (e) {
                say((e as Error).message);
              } finally {
                lock(false);
              }
            }}
          >
            <label>
              Diagnosis assessment
              <select
                aria-label="Diagnosis assessment"
                value={correct ? "correct" : "incorrect"}
                onChange={(e) => set(e.target.value === "correct")}
              >
                <option value="correct">Correct</option>
                <option value="incorrect">Incorrect</option>
              </select>
            </label>
            {!correct &&
              (d.snapshot.kind === "workflow" ? (
                <select
                  name="correction"
                  aria-label="Correct diagnosis"
                  required
                  defaultValue=""
                >
                  <option value="">Select corrected diagnosis</option>
                  {categories
                    .filter((k) => k !== prediction)
                    .map((k) => (
                      <option key={k} value={k}>
                        {pretty(k)}
                      </option>
                    ))}
                </select>
              ) : (
                <input
                  required
                  name="correction"
                  aria-label="Correct diagnosis"
                  maxLength={180}
                  placeholder="Correct diagnosis"
                />
              ))}
            <label>
              Supporting evidence
              <textarea name="reason" required minLength={3} maxLength={600} />
            </label>
            <label>
              Successful solution (optional)
              <textarea
                value={solution}
                onChange={(e) => {
                  write(e.target.value);
                  if (!e.target.value) reuse("");
                }}
                maxLength={600}
              />
            </label>
            <label>
              Retest record ID
              <input
                name="reference"
                pattern="[A-Za-z0-9_\-]{1,48}"
                required={!!solution}
              />
            </label>
            <p>
              Only share steps you retested successfully. Omit credentials and
              personal data. Saving replaces the current label and preserves the
              previous entry.
            </p>
            <button className="primary" disabled={busy}>
              Save feedback
            </button>
          </form>
        </details>
      )}
      {message && <p role="status">{message}</p>}
    </section>
  );
}

type Score = { model: string; prompt: string; prediction: string };
type Row = {
  id: string;
  case_id: string;
  kind: string;
  signals: string[];
  baseline?: string;
  prediction: string;
  expected: string;
  scores: Score[];
};
export function Dataset({ version }: { version: number }) {
  const { allowed, refresh } = useSession();
  const { data: d, error } = useData<{
    rows: Row[];
    patches: Record<string, number>;
    prompt: string;
  }>("/dashboard/learning", version);
  const [busy, lock] = useState(""),
    [message, say] = useState("");
  const [model, choose] = useState("llama3.2:latest");
  if (!d) return error ? <p>{error}</p> : null;
  const rows = d.rows,
    work = rows.filter((r) => r.kind === "workflow");
  return (
    <section className="panel" aria-label="Workspace learning">
      <div className="row">
        <h2>Workspace learning</h2>
        {allowed("admin") && (
          <label>
            Local model
            <select
              aria-label="Local model"
              disabled={!!busy}
              value={model}
              onChange={(e) => choose(e.target.value)}
            >
              <option>llama3.2:latest</option>
              <option>qwen3.5:9b</option>
            </select>
          </label>
        )}
      </div>
      <p>
        {rows.length} labeled incidents ·{" "}
        {rows.filter((r) => r.prediction !== r.expected).length} corrected ·{" "}
        {d.patches.approved || 0} patches approved · {d.patches.rejected || 0}{" "}
        rejected · {d.patches.revision_requested || 0} revisions requested
      </p>
      <p>
        Workflow accuracy{" "}
        {work.filter((r) => r.prediction === r.expected).length}/{work.length} ·
        Rules {work.filter((r) => r.baseline === r.expected).length}/
        {work.length} · Prompt <code>{d.prompt}</code>
      </p>
      <p>
        Latest human label per incident. Local replay uses only workflow
        signals. Alerts have separate free-text labels.
      </p>
      {message && <p role="status">{message}</p>}
      <div className="scroll">
        <table className="learningScores">
          <thead>
            <tr>
              {[
                "Case",
                "Expected",
                "Workflow or RCA",
                "Rules",
                "Local model + evidence check",
              ].map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>
                  <a href={route(r.case_id)}>{code(r.case_id)}</a>
                  <details>
                    <summary>Signals</summary>
                    {r.signals.join(", ")}
                  </details>
                </td>
                <td>{pretty(r.expected)}</td>
                <td>{pretty(r.prediction)}</td>
                <td>{pretty(r.baseline)}</td>
                <td>
                  {r.scores.map((s) => (
                    <p key={s.model + s.prompt}>
                      {s.model}
                      <br />
                      {s.prompt}
                      <br />
                      {pretty(s.prediction)} ·{" "}
                      {s.prediction === r.expected ? "Match" : "Mismatch"}
                    </p>
                  ))}
                  {r.kind === "workflow" && allowed("admin") && (
                    <button
                      disabled={!!busy}
                      onClick={async () => {
                        lock(r.id);
                        say("");
                        try {
                          await api(
                            "/dashboard/learning/" +
                              r.id +
                              "?name=" +
                              encodeURIComponent(model),
                            {},
                          );
                          refresh();
                        } catch (e) {
                          say((e as Error).message);
                        } finally {
                          lock("");
                        }
                      }}
                    >
                      {busy === r.id ? "Running…" : "Compare locally"}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
