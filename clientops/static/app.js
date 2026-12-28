"use strict";
const pick = id => document.getElementById(id);
const text = (id, value) => { pick(id).textContent = value; };
let secured = false;
fetch("/health").then(r => r.json()).then(info => {
  secured = info.authentication === "oidc";
  pick("demo-token").hidden = secured;
  pick("token").disabled = secured;
  pick("signin").hidden = !secured;
  pick("reviews").hidden = !secured;
}).catch(() => text("status", "Unable to check authentication mode."));
async function verifyPatch(id) {
  pick("verify").disabled = true;
  pick("run").disabled = true;
  text("qa-status", "Reproducing the failure and checking the candidate…");
  try {
    const res = await fetch("/incidents/" + encodeURIComponent(id) + "/remediation",
      {method:"POST", cache:"no-store"});
    const report = await res.json();
    if (!res.ok) throw new Error(report.detail || "Verification failed.");
    text("qa-status", "Verified · Awaiting human review · No patch applied");
    const describe = stage => {
      const [outcome, charges, attempts] = stage.observed;
      return pretty(outcome) + " · Charges " + charges + " · Attempts " + attempts;
    };
    text("qa-detail", [
      report.explanation, report.sensitive_change ? "Payment code requires careful review." : "",
      "Base " + report.base_revision, "Before · " + describe(report.before),
      "After · " + describe(report.after),
      "Passed · " + Object.keys(report.after.controls).map(pretty).join(", ") + ", dependencies, static checks",
      "Citations · " + report.evidence_ids.join(", "), report.diff, "SHA-256 " + report.digest
    ].join("\n"));
  } catch (error) {
    text("qa-status", error.message);
  } finally {
    pick("verify").disabled = false;
    pick("run").disabled = false;
  }
}
const pretty = value => value.replace(/_/g, " ");
const list = (id, items) => {
  pick(id).replaceChildren(...items.map(value => {
    const li = document.createElement("li");
    li.textContent = value;
    return li;
  }));
};
function selectSource() {
  const live = pick("scenario").value === "live";
  pick("trace-label").hidden = !live;
  pick("trace").disabled = !live;
  pick("trace").required = live;
}
pick("scenario").addEventListener("change", selectSource);
selectSource();
pick("case-form").addEventListener("submit", async event => {
  event.preventDefault();
  pick("run").disabled = true;
  pick("result").hidden = true;
  text("status", "Collecting and reviewing evidence…");
  try {
    const headers = {"Content-Type": "application/json"};
    if (!secured) headers.Authorization = "Bearer " + pick("token").value.trim();
    const created = await fetch("/incidents", {
      method: "POST", headers, cache: "no-store",
      body: JSON.stringify({scenario: pick("scenario").value === "live" ? "live:" + pick("trace").value : pick("scenario").value, ticket: pick("ticket").value})
    });
    if (created.status === 401) throw new Error(secured ? "Sign in with Keycloak to continue." : "Copy a current token from the server terminal.");
    if (created.status === 403) throw new Error("Your role cannot create incidents.");
    if (!created.ok) throw new Error("Could not create the investigation.");
    const entry = await created.json();
    const response = await fetch("/incidents/" + encodeURIComponent(entry.id) + "/investigate",
                                 {method:"POST", headers, cache: "no-store"});
    if (response.status === 403) throw new Error("Incident created. An investigator must start the investigation.");
    if (!response.ok) throw new Error("Investigation failed. Check that the local agent services are running.");
    let result = await response.json();
    if (response.status === 202) {
      const run = result.run_id;
      const deadline = Date.now() + 180000;
      while (result.run_id !== run || !["reviewed", "failed"].includes(result.status)) {
        if (Date.now() > deadline) throw new Error("Still pending. Check incident " + entry.id);
        text("status", "Incident " + entry.id + " · " +
          (result.run_id === run && result.timeline ? pretty(result.timeline.at(-1).stage) : "queued"));
        await new Promise(resolve => setTimeout(resolve, 750));
        const poll = await fetch("/incidents/" + encodeURIComponent(entry.id), {headers, cache:"no-store"});
        if (!poll.ok) throw new Error("Unable to check incident " + entry.id);
        result = await poll.json();
      }
      if (result.status === "failed") throw new Error(pretty(result.timeline.at(-1).stage));
    }
    const item = result.result;
    text("verdict", "Review: " + pretty(item.review.verdict));
    text("explain", item.review.reason);
    text("next", item.review.next_check);
    list("evidence", item.evidence.map(row => row.id + " · " + row.detail));
    list("timeline", result.timeline.map(row => pretty(row.stage)));
    text("draft", item.report.customer_draft);
    text("comparison", "Initial: " + pretty(item.hypothesis.verdict) +
         " · Reviewer: " + pretty(item.review.verdict) + " · Baseline: " + pretty(item.baseline.verdict));
    text("timing", "Workflow: " + item.elapsed_ms + " ms · A2A calls: " + item.a2a_calls + " · MCP calls: " + item.mcp_calls);
    text("status", "Investigation reviewed. No action was taken.");
    const signals = new Set(item.evidence.map(row => row.signal));
    pick("engineering").hidden = !(secured && item.review.verdict === "checkout_failure" &&
      signals.has("github_code") && (signals.has("span_invalid_quote") || signals.has("span_duplicate_charge")));
    text("qa-status", "");
    text("qa-detail", "");
    pick("verify").onclick = () => verifyPatch(entry.id);
    pick("result").hidden = false;
  } catch (error) {
    text("status", error instanceof Error ? error.message : "Investigation failed.");
  } finally {
    pick("run").disabled = false;
  }
});
