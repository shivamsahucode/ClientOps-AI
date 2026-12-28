import { Dataset } from "./learning";
import { useState } from "react";
import results from "../docs/evaluation.json";
import { useSession, useData, State, ms } from "./lib";
type Rate = { passed: number; total: number };
const rate = ({ passed, total }: Rate) =>
  total ? passed + " / " + total : "—";
export default function Evaluation({ version }: { version: number }) {
  const [held, set] = useState(false);
  const { allowed } = useSession();
  const access = allowed("admin", "auditor");
  const { data: d, error } = useData<Record<string, number>>(
    access ? "/dashboard/evaluation" : "",
    version,
  );
  const group = held ? "held_out" : "all";
  const model = results.ollama[group];
  const prompts = new Set(
    results.ollama.records
      .filter((r) => !held || r.split === "held_out")
      .map((r) => r.model_prompt),
  );
  const rejected = results.ollama.records.filter(
    (r) => (!held || r.split === "held_out") && r.raw_verdict !== r.verdict,
  );
  return (
    <>
      {access && <Dataset version={version} />}
      <div className="row">
        <h2>Synthetic benchmark</h2>
        <label>
          <input
            type="checkbox"
            checked={held}
            onChange={(e) => set(e.target.checked)}
          />{" "}
          Held-out cases only
        </label>
      </div>
      <p>
        Saved local run · {results.rules[group].cases} cases · $0 in external
        API charges
      </p>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {[
                "Method",
                "Correct",
                "Diagnosed",
                "Valid citations",
                "Correct abstentions / all abstentions",
                "P95 time",
              ].map((x) => (
                <th key={x}>{x}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(["rules", "workflow", "ollama"] as const).map((k) => {
              const r = results[k][group];
              return (
                <tr key={k}>
                  <td>
                    {
                      {
                        rules: "Direct rules",
                        workflow: "Workflow replay",
                        ollama: results.local_model.name + " + evidence check",
                      }[k]
                    }
                  </td>
                  <td>{rate(r.accuracy)}</td>
                  <td>{rate(r.diagnosis)}</td>
                  <td>{rate(r.citation_support)}</td>
                  <td>{rate(r.abstention_precision)}</td>
                  <td>{r.p95_ms.toFixed(3)} ms</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p>
        Diagnosis counts answerable cases. A dash means no claims to check.
        Replay uses the same rules with in-memory agent calls. Model timing
        includes local HTTP.
      </p>
      <h3>Local model before evidence checks</h3>
      <p>
        Raw verdicts correct · {rate(model.raw_accuracy)} across {prompts.size}{" "}
        distinct normalized prompts. Fault names are replaced with local aliases
        before inference. The evidence check verifies the proposed category and
        builds citations from matching signals. Unsupported claims become
        abstentions.
      </p>
      <details>
        <summary>Rejected model claims · {rejected.length}</summary>
        {rejected.map((r) => (
          <p key={r.case}>
            <strong>{r.case}</strong> · {r.raw_verdict} → {r.verdict}
            <br />
            {r.signals.join(", ")}
          </p>
        ))}
      </details>
      {access && (
        <>
          <h3>Tenant operations</h3>
          {d ? (
            <>
              <div className="scroll">
                <table>
                  <tbody>
                    {[
                      [
                        "Reproduced in saved candidates",
                        d.reproduced,
                        d.candidates,
                      ],
                      [
                        "Regression passed in saved candidates",
                        d.passed,
                        d.candidates,
                      ],
                      [
                        "Recovered after interrupted attempts",
                        d.recovered,
                        d.interrupted,
                      ],
                      [
                        "Human approvals among decisions",
                        d.accepted,
                        d.decisions,
                      ],
                    ].map(([label, n, total]) => (
                      <tr key={label}>
                        <td>{label}</td>
                        <td>{total ? n + " / " + total : "No observations"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p>
                Mean completed run {ms(d.mean_ms)} · {d.denied} policy denials ·{" "}
                {d.unavailable} unavailable checks
              </p>
            </>
          ) : (
            <State error={error} />
          )}
        </>
      )}
      <h3>Incident history</h3>
    </>
  );
}
