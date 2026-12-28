import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { chromium } from "playwright-core";
import { resolve, sep } from "node:path";
let browser;
before(async () => {
  browser = await chromium.launch({
    executablePath:
      process.env.CHROME_PATH ||
      "C:/Program Files/Google/Chrome/Application/chrome.exe",
  });
});
after(async () => browser?.close());
const origin = "http://127.0.0.1:8000",
  id = "a".repeat(32),
  base = "/incidents/" + id;
const binding = {
  patch_id: "b".repeat(32),
  repository: "example/demo",
  digest: "d".repeat(64),
  base_revision: "c".repeat(40),
  action: "draft_pr",
};
const incident = {
  id,
  ticket: "Shipping fee",
  scenario: "release",
  status: "new",
  timeline: [],
  created_at: new Date().toISOString(),
};
const check = {
  observed: ["ok", 1, 1],
  controls: { retry: true },
  dependencies: true,
};
const packet = {
  binding,
  case_id: id,
  status: "pending",
  created_at: incident.created_at,
  ticket: incident.ticket,
  review: { reason: "Format mismatch" },
  audit: [],
  evidence: [],
  verification: {
    digest: binding.digest,
    qa: {
      version: 25,
      digest: binding.digest,
      checks: [
        "Unit tests",
        "Integration tests",
        "API contracts",
        "Regression",
        "Static analysis",
        "Dependencies",
        "Line coverage",
        "Performance",
        "Secret scan",
        "Environment",
      ].map((label) => ({
        label,
        before: "Checked",
        after: "Checked",
        status: "passed",
      })),
    },
    diff: "+ fix",
    test: { fault: "shipping", expected: check.observed },
    before: check,
    after: check,
    evidence_ids: [],
    static_checks: [],
  },
};
async function setup(t, role, width = 1360, tenant = "north") {
  const p = await browser.newPage({ viewport: { width, height: 820 } }),
    errors = [],
    posts = [];
  p.setDefaultTimeout(5000);
  p.on("pageerror", (e) => errors.push(e.message));
  t.after(async () => {
    await p.close();
    assert.deepEqual(errors, []);
  });
  let running = false,
    reads = 0;
  await p.route("**/*", async (r) => {
    const req = r.request(),
      url = new URL(req.url()),
      path = url.pathname;
    if (url.origin !== origin) {
      errors.push(url.origin);
      return r.abort();
    }
    if (path === "/" || path.startsWith("/_next/")) {
      const file = resolve("out", path === "/" ? "index.html" : path.slice(1));
      assert(file.startsWith(resolve("out") + sep));
      return r.fulfill({
        path: file,
        headers: { "Referrer-Policy": "same-origin" },
      });
    }
    if (req.method() === "POST") {
      assert.equal(await req.headerValue("origin"), origin);
      posts.push([path, req.postDataJSON()]);
    }
    if (!role && path === "/dashboard")
      return r.fulfill({ status: 401, json: {} });
    if (path === base + "/investigate") {
      running = true;
      return r.fulfill({
        status: 202,
        json: { status: "accepted", run_id: "demo" },
      });
    }
    if (role === "new" && path === "/dashboard")
      return r.fulfill({
        status: 403,
        json: { detail: "Invitation required" },
      });
    const alert = {
      case_id: id,
      ticket: "Payment failure",
      application: "Store",
      environment: "production",
      team: "Engineering",
      service: "billing",
      severity: "critical",
      priority: "P1",
      occurrences: 2,
      source: "telemetry",
      last_seen: incident.created_at,
      due_at: incident.created_at,
    };
    const routes = {
      "/knowledge": req.method() === "POST" ? { id } : [],
      "/knowledge/ask": {
        status: "answered",
        answer: "Check the billing queue.",
        citations: [1],
        sources: [
          {
            id,
            title: "Billing guide",
            part: 1,
            passage: "Inspect queue depth.",
          },
        ],
      },
      "/alerts": [alert],
      "/applications/shop/alerts/production/support": { id },
      [base + "/agents"]: { id: "job" },
      [base + "/alert"]: {
        ai_job: posts.some(([path]) => path === base + "/agents")
          ? {
              status: "review",
              started: incident.created_at,
              seen: incident.created_at,
              model: "llama3.2:latest",
              suggestion: "Inspect the billing queue.",
              references: [{ number: 1, title: "Observed trace" }],
              baseline: {
                recent: 3,
                recent_failed: 2,
                prior: 10,
                prior_failed: 0,
              },
            }
          : null,
        ...alert,
        investigation: {
          candidate: role === "support" ? null : "billing",
          target: "billing",
          reason: "Check dependencies",
          exact: role !== "support",
          truncated: false,
          spans: 2,
          failed: 1,
          log_services: ["billing"],
          repositories: ["org/store"],
          dependencies: ["db"],
          services: [
            {
              name: "billing",
              spans: 2,
              failures: 1,
              exceptions: 1,
              codes: [503],
            },
          ],
        },
      },
      [base + "/triage"]: { ok: true },
      "/applications":
        req.method() === "POST"
          ? { id: "shop" }
          : [
              {
                id: "shop",
                name: "Store",
                services: [
                  {
                    id: "billing",
                    name: "billing",
                    environment: "production",
                    repositories: ["team/billing"],
                    monitoring: ["prometheus"],
                    dependencies: [],
                    health: "up",
                  },
                ],
              },
            ],
      "/applications/shop/telemetry/production": {
        summary: [
          { signal: "logs", errors: 1, total: 1, latest: incident.created_at },
        ],
        rows: [
          {
            signal: "logs",
            failed: true,
            service: "billing",
            trace_id: id,
            detail: { severity: "error" },
            received_at: incident.created_at,
          },
        ],
      },
      "/applications/shop/telemetry/production/rotate": { token: "test-only" },
      "/applications/shop/services": { id: "checkout" },
      "/applications/shop/health/production": { checked: 1, available: true },
      "/integrations": ["github", "prometheus", "loki", "tempo"].map(
        (provider) => ({ provider, mode: "default", endpoints: [] }),
      ),
      "/integrations/github/save": { status: "saved" },
      "/integrations/github/test": { status: "healthy" },
      "/integrations/github/disconnect": { status: "disconnected" },
      "/team/members": [
        {
          id: "1",
          email: "owner@example.test",
          role: "admin",
          owner: true,
          self: true,
        },
        { id: "2", email: "member@example.test", role: "support" },
      ],
      "/team/members/2": { role: "auditor" },
      "/workspace": { name: "Acme", workspace: "Operations" },
      "/team/invitations": { sent: true },
      "/health": { orchestration: "temporal" },
      "/dashboard": {
        tenant,
        organization: { name: "Acme", workspace: "Support" },
        roles: [role],
        counts: { runs: 0, evidence: 0, verified: 0 },
        totals: { new: 1 },
        daily: [],
      },
      "/dashboard/cases":
        url.searchParams.get("q") === "missing" ? [] : [incident],
      "/dashboard/agents": [],
      "/incidents": incident,
      "/incidents/checkout": incident,
      [base]:
        tenant === "org_" + "f".repeat(32)
          ? { ...incident, scenario: "alert", ticket: alert.ticket }
          : running && ++reads > 1
            ? {
                ...incident,
                status: "reviewed",
                run_id: "demo",
                result: {
                  review: {
                    reason: "Test verdict",
                    evidence_ids: [],
                    verdict: "checkout_failure",
                  },
                  evidence: [
                    { signal: "github_code" },
                    { signal: "span_invalid_quote" },
                  ],
                },
              }
            : incident,
      [base + "/remediation"]: packet.verification,
      "/reviews": { items: [packet] },
      [base + "/patches/" + binding.patch_id]: packet,
      [base + "/patches/" + binding.patch_id + "/decision"]: {
        status: role === "reviewer" ? "escalated" : "draft_created",
      },
    };
    if (!routes[path]) return r.fulfill({ status: 404, json: {} });
    return r.fulfill({ json: routes[path] });
  });
  await p.goto(origin);
  return { p, posts };
}
test("application admin maps a dependency and checks environment health", async (t) => {
  const { p, posts } = await setup(t, "admin", 1360, "org_" + "c".repeat(32));
  await p.locator('nav a[href="#applications"]').click();
  await p.getByText("Register application").click();
  await p.getByLabel("Application name").fill("Example");
  await p.getByText("Save application").click();
  await p.getByText("Application saved.").waitFor();
  await p.getByText("Add service").click();
  await p.getByLabel("Service name").fill("checkout-api");
  await p.getByLabel("GitHub repositories").fill("org/web, org/lib");
  await p.getByLabel("billing", { exact: true }).check();
  await p.getByText("Save service").click();
  await p.getByText("Service saved.").waitFor();
  await p.getByText("Check health").click();
  await p.getByText("Health check complete.").waitFor();
  await p.getByLabel("Environment", { exact: true }).selectOption("staging");
  await p.getByText("No services registered in staging.").waitFor();
  assert.deepEqual(posts, [
    ["/applications", { name: "Example" }],
    [
      "/applications/shop/services",
      {
        name: "checkout-api",
        environment: "production",
        repositories: ["org/web", "org/lib"],
        monitoring: ["prometheus", "loki", "tempo"],
        dependencies: ["billing"],
      },
    ],
    ["/applications/shop/health/production", {}],
  ]);
});
test("readers can ask for cited answers without edit access", async (t) => {
  const { p, posts } = await setup(t, "support");
  await p.locator('nav a[href="#knowledge"]').click();
  await p.getByLabel("Question or keywords").fill("Billing timeout");
  await p.getByText("Ask local AI").click();
  await p.getByText("Inspect queue depth.").waitFor();
  await p.getByText(/Check the billing queue/).waitFor();
  assert.equal(await p.getByText("Add document").count(), 0);
  assert.deepEqual(posts, [
    ["/knowledge/ask", { question: "Billing timeout", generate: true }],
  ]);
});
test("admins add workspace knowledge", async (t) => {
  const { p, posts } = await setup(t, "admin");
  await p.locator('nav a[href="#knowledge"]').click();
  await p.getByText("Add document").click();
  await p.getByLabel("Document title").fill("Billing");
  await p.getByLabel("Document text").fill("Check queue");
  await p.getByText("Save document").click();
  await p.getByText("Workspace library").waitFor();
  assert.deepEqual(posts, [
    ["/knowledge", { title: "Billing", body: "Check queue" }],
  ]);
});
test("support reports enter triage without exposing investigation actions", async (t) => {
  const { p, posts } = await setup(t, "support", 1360, "org_" + "f".repeat(32));
  await p.locator('nav a[href="#applications"]').click();
  await p.getByText("Alert sources and support form").click();
  await p.getByLabel("Customer issue").fill("Payment failure");
  await p.getByText("Submit report").click();
  await p.getByText("Payment failure", { exact: true }).waitFor();
  await p.getByText("Insufficient evidence to isolate a service").waitFor();
  assert.equal(await p.getByText("Acknowledge", { exact: true }).count(), 0);
  assert.equal(await p.getByText("Start investigation").count(), 0);
  assert.equal(await p.getByText("Run AI investigation").count(), 0);
  assert.equal(posts[0][0], "/applications/shop/alerts/production/support");
});
test("investigators request evidence and review local AI citations", async (t) => {
  const { p, posts } = await setup(
    t,
    "investigator",
    1360,
    "org_" + "f".repeat(32),
  );
  await p.locator('nav a[href="#alerts"]').click();
  await p.getByText(/2 observations/).click();
  await p.getByText("Run AI investigation").click();
  await p.getByText(/Inspect the billing queue/).waitFor();
  await p.getByText(/Observed trace/).waitFor();
  await p.getByText(/Previous 10 minutes/).waitFor();
  assert.deepEqual(posts, [[base + "/agents", {}]]);
});
test("investigators acknowledge grouped alerts", async (t) => {
  const { p, posts } = await setup(
    t,
    "investigator",
    1360,
    "org_" + "f".repeat(32),
  );
  await p.locator('nav a[href="#alerts"]').click();
  await p.getByText(/2 observations/).click();
  const report = p.getByRole("region", { name: "Application investigation" });
  await report.getByText("Investigate billing first").waitFor();
  await report.getByText(/HTTP 503.*Error logs/).waitFor();
  await report.getByText(/org\/store/).waitFor();
  await p.getByText("Acknowledge", { exact: true }).click();
  await p.getByText("Triage saved.").waitFor();
  assert.deepEqual(posts, [[base + "/triage", { action: "acknowledge" }]]);
});
test("telemetry shows one-time key and correlated errors", async (t) => {
  const { p, posts } = await setup(t, "admin");
  await p.locator('nav a[href="#applications"]').click();
  await p.getByText("Open telemetry").click();
  await p.getByText("Create ingestion key").click();
  await p.getByText("Hide key").waitFor();
  assert.equal(
    await p.getByLabel("Ingestion key", { exact: true }).inputValue(),
    "test-only",
  );
  await p.getByText("Hide key").click();
  await p.getByLabel("Signal type").selectOption("logs");
  await p.getByText(/Trace aaaa/).click();
  await p.getByText("All signals").waitFor();
  await p.getByText("severity error").waitFor();
  assert.equal(await p.locator('input[value="test-only"]').count(), 0);
  assert.deepEqual(posts, [
    ["/applications/shop/telemetry/production/rotate", {}],
  ]);
});
test("catalog is read-only for support on mobile", async (t) => {
  const { p, posts } = await setup(t, "support", 375);
  await p.getByLabel("Navigation").click();
  await p.locator('nav a[href="#applications"]').click();
  await p.getByText("team/billing", { exact: false }).waitFor();
  assert.equal(await p.getByText("Add service").count(), 0);
  assert.equal(await p.getByText("Check health").count(), 0);
  assert(
    await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  );
  assert.deepEqual(posts, []);
});
test("signed out offers login, signup and recovery", async (t) => {
  const { p } = await setup(t, null, 375);
  await p.locator('a[href="/auth/login"]').waitFor();
  await p.locator('a[href="/auth/login?signup=true"]').waitFor();
  await p.locator('a[href="/auth/forgot"]').waitFor();
  assert.equal(await p.locator("nav").count(), 0);
});
test("only admin sees the invitation form", async (t) => {
  for (const role of ["admin", "support"]) {
    const { p, posts } = await setup(t, role);
    await p.locator('nav a[href="#settings"]').click();
    await p.getByText("Open classic console", { exact: false }).waitFor();
    const send = p.getByText("Send invitation");
    if (role === "support") {
      assert.equal(await send.count(), 0);
      continue;
    }
    await p.getByLabel("Email address").fill("new@example.test");
    await send.click();
    await p.getByText("Invitation sent to the local mailbox.").waitFor();
    assert.deepEqual(posts, [
      ["/team/invitations", { email: "new@example.test" }],
    ]);
  }
});
test("verified account can switch between joining and creating", async (t) => {
  const { p } = await setup(t, "new");
  await p.getByText("New organization").click();
  await p.getByLabel("Workspace name").fill("Operations");
  await p.getByText("Join team", { exact: true }).click();
  await p.getByLabel("Invitation code").waitFor();
});
test("administrator edits workspace and changes a member role", async (t) => {
  const { p, posts } = await setup(t, "admin");
  await p.locator('nav a[href="#settings"]').click();
  await p.getByLabel("Workspace name").fill("Operations");
  await p.getByText("Save changes").click();
  await p.getByText("Workspace saved.").waitFor();
  assert.equal(await p.locator('select[aria-label^="Role for"]').count(), 1);
  p.once("dialog", (d) => d.accept());
  await p.getByLabel("Role for member@example.test").selectOption("auditor");
  await p.getByText("Role updated.").waitFor();
  assert.deepEqual(posts, [
    ["/workspace", { name: "Acme", workspace: "Operations" }],
    ["/team/members/2", { role: "auditor" }],
  ]);
});
test("workspace admins can assign reviewer and approver roles", async (t) => {
  const { p, posts } = await setup(t, "admin", 1360, "org_" + "d".repeat(32));
  await p.locator('nav a[href="#settings"]').click();
  const role = p.getByLabel("Role for member@example.test");
  await role.waitFor();
  assert((await role.locator("option").allTextContents()).includes("reviewer"));
  p.once("dialog", (d) => d.accept());
  await role.selectOption("approver");
  await p.getByText("Role updated.").waitFor();
  assert.deepEqual(posts, [["/team/members/2", { role: "approver" }]]);
});
test("mobile search and support role limits", async (t) => {
  const { p } = await setup(t, "support", 375);
  await p.locator("td a").first().waitFor();
  assert(
    await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  );
  await p.getByLabel("Navigation").click();
  await p.locator('nav a[href="#incidents"]').click();
  await p.getByRole("searchbox").fill("missing");
  await p.getByText("No matching records.").waitFor();
  await p.getByRole("searchbox").fill("");
  await p.locator("td a").first().click();
  await p.getByText("Investigation graph").waitFor();
  assert.equal(await p.getByText("Start investigation").count(), 0);
  assert.equal(await p.getByText("Run AI investigation").count(), 0);
  assert(
    await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  );
  await p.getByLabel("Navigation").click();
  await p.locator('nav a[href="#audit"]').click();
  await p.getByText(/available to administrators/).waitFor();
});
test("an admin can save, test and disconnect a reader without disclosing it", async (t) => {
  const { p, posts } = await setup(t, "admin", 1360, "org_" + "c".repeat(32));
  await p.locator('nav a[href="#integrations"]').click();
  const card = p.getByRole("region", { name: "GitHub" });
  await card.getByText("Configure").click();
  await card.getByLabel("Repository").fill("org/demo");
  await card.getByLabel("Read token").fill("fake-reader");
  await card.getByText("Save connection").click();
  await card.getByText(/Saved\./).waitFor();
  assert.equal(await card.locator("input[type=password]").count(), 0);
  await card.getByText("Test connection", { exact: true }).click();
  await card.getByText("Connection verified.").waitFor();
  p.once("dialog", (d) => d.accept());
  await card.getByText("Disconnect", { exact: true }).click();
  await card.getByText("disconnected", { exact: true }).waitFor();
  assert.deepEqual(posts, [
    [
      "/integrations/github/save",
      {
        repository: "org/demo",
        environment: "production",
        token: "fake-reader",
      },
    ],
    ["/integrations/github/test", {}],
    ["/integrations/github/disconnect", {}],
  ]);
});
test("workspace generates a local order without a trace or tenant override", async (t) => {
  const { p, posts } = await setup(t, "admin", 1360, "org_" + "b".repeat(32));
  await p.locator('nav a[href="#integrations"]').click();
  await p.getByText(/Optional read-only history/).waitFor();
  await p.getByText("New incident", { exact: true }).click();
  await p.getByLabel("Customer ticket").fill("Invalid quote");
  await p.getByLabel("Evidence source").selectOption("checkout");
  await p.getByLabel("Checkout fault").selectOption("INC-006");
  assert.equal(await p.getByLabel("Trace ID").count(), 0);
  await p.getByText("Create incident").click();
  await p.getByText("Start investigation").click();
  await p.getByText("Test verdict").waitFor();
  await p.getByText("Generate & verify patch").click();
  await p.getByText("QA checks").waitFor();
  assert.deepEqual(posts, [
    ["/incidents/checkout", { ticket: "Invalid quote", fault: "INC-006" }],
    [base + "/investigate", {}],
    [base + "/remediation", {}],
  ]);
});
test("create and start a live trace investigation", async (t) => {
  const { p, posts } = await setup(t, "investigator");
  await p.getByText("New incident").click();
  await p.getByLabel("Customer ticket").fill("Shipping fee");
  await p.getByLabel("Evidence source").selectOption("live");
  await p.getByLabel("Trace ID").fill(id);
  await p.getByText("Create incident").click();
  await p.getByText("Start investigation").click();
  await p.getByText("Test verdict").waitFor();
  assert.deepEqual(posts, [
    ["/incidents", { ticket: "Shipping fee", scenario: "live:" + id }],
    [base + "/investigate", {}],
  ]);
});
for (const tenant of ["north", "org_" + "c".repeat(32)])
  test(
    tenant +
      " approver cancellation sends nothing, confirmation binds exact patch",
    async (t) => {
      const { p, posts } = await setup(t, "approver", 1360, tenant);
      await p.locator('nav a[href="#reviews"]').click();
      await p.locator("a.entry").click();
      const button = p.getByText("Approve & create draft PR");
      p.once("dialog", (d) => d.dismiss());
      await button.click();
      assert.deepEqual(posts, []);
      p.once("dialog", (d) => d.accept());
      await button.click();
      await p.getByText("draft created").waitFor();
      assert.deepEqual(posts, [
        [
          base + "/patches/" + binding.patch_id + "/decision",
          { binding, decision: "approved", note: "" },
        ],
      ]);
    },
  );

test("reviewer can escalate only with a note and cannot publish", async (t) => {
  const { p, posts } = await setup(
    t,
    "reviewer",
    1360,
    "org_" + "c".repeat(32),
  );
  await p.locator('nav a[href="#reviews"]').click();
  await p.locator("a.entry").click();
  await p.getByText("Escalate").click();
  await p.getByText("Enter a review note first.").waitFor();
  assert.deepEqual(posts, []);
  assert.equal(await p.getByText("Approve & create draft PR").count(), 0);
  await p.getByLabel("Review note").fill("Check fee units");
  await p.getByText("Escalate").click();
  await p.getByText("escalated", { exact: true }).waitFor();
  assert.deepEqual(posts, [
    [
      base + "/patches/" + binding.patch_id + "/decision",
      { binding, decision: "escalated", note: "Check fee units" },
    ],
  ]);
});

test("evaluation split and benchmark denominators", async (t) => {
  const { p } = await setup(t, "support");
  await p.locator('nav a[href="#evaluations"]').click();
  await p.getByText(/38 cases/).waitFor();
  await p.getByLabel("Held-out cases only").check();
  await p.getByText(/12 cases/).waitFor();
  await p.getByText(/Raw verdicts correct.*\/ 12/).waitFor();
  await p.getByText(/Rejected model claims/).click();
  assert.equal(await p.getByText("Tenant operations").count(), 0);
});
