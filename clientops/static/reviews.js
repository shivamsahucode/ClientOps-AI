"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const name = s => s.replaceAll("_", " ");
  const status = message => { byId("review-status").textContent = message; };
  const form = byId("decision");
  let current, roles = [], offset = 0, busy = false;
  const path = item => "/incidents/" + encodeURIComponent(item.case_id) +
    "/patches/" + encodeURIComponent(item.binding.patch_id);
  async function request(url, payload) {
    const response = await fetch(url, payload ? {
      method: "POST", headers: {"Content-Type":"application/json"},
      body: JSON.stringify(payload), cache:"no-store"
    } : {cache:"no-store"});
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Request failed. Refresh the queue.");
    return data;
  }
  async function run(task) {
    if (busy) return;
    busy = true;
    byId("reviews").setAttribute("aria-busy", "true");
    try { await task(); }
    catch (e) { status(e.message); byId("review-outcome").textContent = e.message; }
    finally { busy = false; byId("reviews").removeAttribute("aria-busy"); }
  }
  function section(title, content) {
    const heading = document.createElement("h3");
    heading.textContent = title;
    const block = document.createElement("pre");
    block.textContent = content;
    byId("review-content").append(heading, block);
  }
  async function inspect(item) {
    byId("inspection").hidden = true;
    const d = await request(path(item));
    current = d;
    const q = d.verification;
    byId("review-title").textContent = q.test.fault + " · " + name(d.status);
    byId("risk").textContent = q.sensitive_change ?
      "High risk · Payment idempotency. Review charge reconciliation and retry behavior." :
      "Moderate risk · Shipping prices. Check fee units and compatibility with older quotes.";
    byId("review-content").replaceChildren();
    section("Customer ticket", d.ticket);
    section("Diagnosis", d.review.reason + " " + d.review.next_check);
    section("Evidence", d.evidence.filter(r => q.evidence_ids.includes(r.id)).map(r => r.id + " · " + r.detail).join("\n"));
    section("Draft target", d.binding.repository + " → main\nBase " + d.binding.base_revision +
      "\nPatch " + d.binding.patch_id + "\nSHA-256 " + d.binding.digest);
    const outcome = step => {
      const [result, charges, attempts] = step.observed;
      return name(result) + " · " + charges + " charge(s), " + attempts + " attempt(s)";
    };
    section("Sandbox reproduction", "Before · " + outcome(q.before) + "\nAfter · " + outcome(q.after) +
      "\nExpected · " + q.test.expected.join(" / "));
    section("QA and security", "Isolated lab with simulated dependencies\n" +
      Object.entries(q.after.controls).map(([key,value]) => name(key) + (value ? " passed" : " failed")).join("\n") +
      "\nDependency check " + (q.after.dependencies ? "passed" : "failed") +
      "\nStatic checks · " + q.static_checks.join(", ") + "\nImage " + q.image);
    section("Proposed change", q.explanation + "\n\n" + q.diff);
    section("Audit", d.audit.map(e => e.at + " · " + name(e.stage) + " " +
      (e.detail.subject || "") + " " + (e.detail.note || e.detail.reason || "")).join("\n"));
    const pending = ["pending","escalated"].includes(d.status);
    const approver = roles.includes("approver");
    form.reset();
    for (const button of form.querySelectorAll("button")) {
      button.hidden = button.value === "retry" ? !(approver && d.status === "approved") :
        button.value === "escalated" ? !(d.status === "pending" && (roles.includes("reviewer") || approver)) :
        !(approver && pending);
    }
    form.hidden = !form.querySelector("button:not([hidden])");
    byId("reason").parentElement.hidden = !pending;
    const output = byId("review-outcome");
    output.textContent = d.status === "approved" ? "Approval recorded. Draft creation is pending." : "";
    if (d.url) {
      const link = document.createElement("a");
      link.href = d.url;
      link.textContent = "View draft on GitHub";
      output.append(link);
    }
    for (const b of byId("queue").children) {
      b.setAttribute("aria-current",String(b.dataset.patch === d.binding.patch_id));
    }
    byId("inspection").hidden = false;
  }
  async function load(more=false) {
    if (!more) { offset = 0; byId("queue").replaceChildren(); byId("inspection").hidden = true; }
    status("Loading reviews…");
    const page = await request("/reviews?offset=" + offset);
    roles = page.roles;
    for (const item of page.items) {
      const button = document.createElement("button");
      button.dataset.patch = item.binding.patch_id;
      button.textContent = name(item.status) + " · " + item.binding.repository + " · " +
        item.binding.base_revision.slice(0,7) + " · " + item.case_id.slice(0,8) +
        " · " + new Date(item.created_at).toLocaleString();
      button.onclick = () => run(() => inspect(item));
      byId("queue").append(button);
    }
    offset += page.items.length;
    byId("older").hidden = page.items.length < 50;
    status(offset ? "Select a patch to inspect the evidence and diff." : "No verified candidates.");
  }
  form.onsubmit = event => {
    event.preventDefault();
    const action = event.submitter?.value;
    if (!action || busy) return;
    const note = byId("reason").value.trim();
    const retry = action === "retry";
    const output = byId("review-outcome");
    if (!retry && action !== "approved" && !note) { output.textContent = "Add a review note first."; return; }
    if ((retry || action === "approved") && !confirm("Create a GitHub draft PR for " + current.binding.repository +
        " at " + current.binding.base_revision + "? This writes a new branch. No merge or deployment.")) return;
    run(async () => {
      const item = current;
      output.textContent = "Recording review…";
      const result = await request(path(item) + (retry ? "/draft" : "/decision"),
        retry ? item.binding : {binding:item.binding,decision:action,note});
      await load();
      await inspect(item);
      if (result.publication_error) output.textContent = "Approval recorded. " + result.publication_error;
    });
  };
  byId("reviews").ontoggle = () => { if (byId("reviews").open) run(() => load()); };
  byId("refresh").onclick = () => run(() => load());
  byId("older").onclick = () => run(() => load(true));
})();
