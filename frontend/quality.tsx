export type QualityReport = {
  version: number;
  digest: string;
  checks: {
    label: string;
    before: string;
    after: string;
    status: "passed" | "failed" | "missing";
  }[];
};

export function meetsPolicy(report: QualityReport | undefined, digest: string) {
  return (
    report?.version === 25 &&
    report.digest === digest &&
    report.checks.length === 10 &&
    report.checks.every(
      (row, i) =>
        row.status === "passed" || (i < 3 && row.status === "missing"),
    ) &&
    report.checks.slice(0, 3).some((r) => r.status === "passed")
  );
}

export function Quality({
  report,
  digest,
  checkout = false,
}: {
  report?: QualityReport;
  digest: string;
  checkout?: boolean;
}) {
  if (!report || report.version !== 25 || report.digest !== digest)
    return (
      <p role="note">
        Current QA evidence is missing. Generate a new comparison before
        approval.
      </p>
    );
  const count = (status: string) =>
    report.checks.filter((r) => r.status === status).length;
  return (
    <section className="qa-report" aria-label="Automated QA">
      <h4>
        Automated QA ·{" "}
        {meetsPolicy(report, digest) ? "Eligible for review" : "Blocked"}
      </h4>
      <p>
        {count("passed")} passed · {count("failed")} failed · {count("missing")}{" "}
        not supplied
      </p>
      <div className="qa-scroll">
        <table aria-label="Before and after verification">
          <thead>
            <tr>
              <th>Check</th>
              <th>Before</th>
              <th>After</th>
              <th>Result</th>
            </tr>
          </thead>
          <tbody>
            {report.checks.map((row) => (
              <tr key={row.label}>
                <th scope="row">{row.label}</th>
                <td>{row.before}</td>
                <td>{row.after}</td>
                <td>
                  <span className={"qa-" + row.status}>
                    {row.status === "missing"
                      ? "Not supplied"
                      : row.status === "passed"
                        ? "Passed"
                        : "Failed"}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        {checkout
          ? "Coverage measures the edited checkout function. Timing measures one checkout."
          : "Coverage measures executable lines in the edited module. Timing measures one function call on the regression input."}{" "}
        The median of seven samples must stay within the larger of 3× baseline
        or {checkout ? "5 ms" : "5 µs"}.
      </p>
      <p>
        Dependency checks cover local package compatibility. The secret scan
        checks source text for known patterns.
      </p>
    </section>
  );
}
