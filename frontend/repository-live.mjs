import { mkdirSync, readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { resolve } from "node:path";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright-core";
import { execFileSync } from "node:child_process";
import assert from "node:assert/strict";
const origin = "http://127.0.0.1:8000";
const python = (code, input = "") =>
  execFileSync(".venv/Scripts/python.exe", ["-c", code], {
    input,
    encoding: "utf8",
  }).trim();
const browser = await chromium.launch({
  executablePath:
    process.env.CHROME_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1080 },
  });
  page.setDefaultTimeout(12000);
  await page.goto(origin + "/auth/login");
  assert.equal(new URL(page.url()).hostname, "127.0.0.1");
  await page.locator("#username").fill("north-admin");
  await page
    .locator("#password")
    .fill(
      python(
        "from clientops.dbconfig import credential;print(credential('KC_NORTH_ADMIN'))",
      ),
    );
  await page.locator("#kc-login").click();
  await page.waitForURL(origin + "/**");
  const post = async (path, data) => {
    const response = await page.request.post(origin + path, {
      headers: { Origin: origin },
      data,
    });
    assert(response.ok(), path + " " + response.status());
    return response.json();
  };
  const id = randomUUID().slice(0, 8);
  const name = "Inventory index " + id;
  const repo = "lab/inventory-" + id;
  const dir = resolve(".tools", "inventory-" + id);
  const approved = resolve(".tools", "repositories", "north.json");
  mkdirSync(dir);
  mkdirSync(resolve(".tools", "repositories"), { recursive: true });
  const git = (...args) =>
    execFileSync("git", args, { cwd: dir, encoding: "utf8" }).trim();
  git("init", "-q");
  const commit = () => {
    git("add", "-A");
    git(
      "-c",
      "user.name=ClientOps lab",
      "-c",
      "user.email=lab@example.invalid",
      "-c",
      "commit.gpgsign=false",
      "commit",
      "-qm",
      "Local inventory fixture",
    );
    return git("rev-parse", "HEAD");
  };
  const file = (path, source) => writeFileSync(resolve(dir, path), source);
  mkdirSync(resolve(dir, "inventory"));
  file(
    "inventory/api.py",
    "from inventory.stock import Stock\n@app.get('/stock')\ndef inventory_count():\n    return Stock.available()\n",
  );
  file(
    "inventory/stock.py",
    "class Stock:\n    def available(self): return 4\n",
  );
  file(
    "server.js",
    "const listStock = () => [];\nrouter.get('/stock-list', listStock);",
  );
  file(
    "Inventory.java",
    'public class Inventory {\n@GetMapping("/inventory")\npublic int remaining() { return 3; }\n}',
  );
  file("legacy.ts", "export function oldHandler() {}");
  file(".env", "DUMMY=never-index-this");
  const first = commit();
  const app = await post("/applications", { name });
  const service = await post("/applications/" + app.id + "/services", {
    name: "inventory",
    environment: "development",
    repositories: [repo],
  });
  const base = "/applications/" + app.id + "/services/" + service.id + "/code/";
  const deny = await page.request.post(origin + base + "refresh", {
    headers: { Origin: origin },
    data: { repository: repo },
  });
  assert([403, 409].includes(deny.status()));
  const config = JSON.stringify({ [repo]: dir });
  writeFileSync(approved, config, { flag: "wx" });
  try {
    await page.goto(origin + "/#applications");
    await page
      .getByLabel("Application", { exact: true })
      .selectOption({ label: name });
    await page
      .getByLabel("Environment", { exact: true })
      .selectOption("development");
    await page.getByText("Explore code", { exact: true }).click();
    const view = page.locator(".code-search:not(.fixes)");
    await view.getByText(/No index yet/).waitFor();
    const click = async (label) => {
      const result = page.waitForResponse((r) =>
        r.url().endsWith(base + "refresh"),
      );
      await view.getByRole("button", { name: label }).click();
      const response = await result;
      assert(response.ok(), await response.text());
    };
    await click("Index repository");
    await view.getByText(first.slice(0, 12)).waitFor();
    const before = await view.textContent();
    for (const expected of [
      "5 files",
      "Python 2",
      "JavaScript 1",
      "Java 1",
      "TypeScript 1",
      "GET /stock",
      "GET /inventory",
      "GET /stock-list",
      "inventory.stock → inventory/stock.py",
      "oldHandler",
      "remaining",
      "Stock",
    ])
      assert(before.includes(expected), expected);
    assert(!before.includes("never-index-this"));
    file(
      "inventory/api.py",
      "from inventory.stock import Stock\n@app.post('/reserve')\ndef reserve_units():\n    return Stock.available()\n",
    );
    git("rm", "-q", "legacy.ts");
    const second = commit();
    await click("Refresh index");
    await view.getByText(second.slice(0, 12)).waitFor();
    const after = await view.textContent();
    assert(after.includes("1 changed · 3 reused · 1 removed"));
    assert(!after.includes("oldHandler") && !after.includes("inventory_count"));
    await view.getByLabel("Search code").fill("reserve");
    await view.getByRole("button", { name: "Search index" }).click();
    await view.getByText("1 matching files", { exact: true }).waitFor();
    assert((await view.textContent()).includes("POST /reserve"));
    await view.screenshot({ path: ".tools/repository-index.png" });
    await click("Refresh index");
    await view.getByText(/0 changed · 4 reused/).waitFor();
    console.log(
      name,
      repo,
      first,
      second,
      "Index, search, authorization, update, deletion and reuse passed",
    );
    if (process.argv.includes("--fixes") || process.argv.includes("--qa")) {
      page.setDefaultTimeout(300000);
      file(
        "stock.py",
        "def remaining_stock(stock, reserved):\n    return stock + reserved\n",
      );
      file(
        "test_stock.py",
        "import unittest\nfrom stock import remaining_stock\nclass StockTests(unittest.TestCase):\n    def test_empty(self): self.assertEqual(remaining_stock(2,5),0)\n    def test_available(self): self.assertEqual(remaining_stock(9,2),7)\n",
      );
      file(
        "test_integration.py",
        `import unittest, sqlite3, os
from stock import remaining_stock

class InventoryIntegration(unittest.TestCase):
    def test_seed(self):
        with sqlite3.connect(os.environ["CLIENTOPS_TEST_DB"]) as db:
            stock = db.execute("SELECT stock FROM inventory WHERE id=1").fetchone()[0]
            self.assertEqual(remaining_stock(stock, 1), 3)
`,
      );
      file(
        "stock_api.py",
        `import json
from stock import remaining_stock

def app(environ, start_response):
    body = json.loads(environ["wsgi.input"].read())
    start_response("200 OK", [("Content-Type","application/json")])
    return [json.dumps({"available": remaining_stock(body["stock"],body["reserved"])}).encode()]
`,
      );
      file(
        "test_contract.py",
        `import unittest, io, json
from stock_api import app

class InventoryContract(unittest.TestCase):
    def test_response(self):
        response = []
        payload = json.dumps({"stock": 8, "reserved": 3}).encode()
        result = app({"wsgi.input": io.BytesIO(payload)},lambda status,headers: response.extend([status,dict(headers)]))
        self.assertEqual(response, ["200 OK", {"Content-Type":"application/json"}])
        self.assertEqual(json.loads(result[0]), {"available": 5})
`,
      );
      let revision = commit();
      await click("Refresh index");
      await view.getByText(revision.slice(0, 12), { exact: true }).waitFor();
      const support = (title) =>
        post("/applications/" + app.id + "/alerts/development/support", {
          event_id: randomUUID(),
          title,
          service: "inventory",
        });
      const unsupported = await support("Update the security policy");
      const incident = await support(
        "remaining_stock returns 11 when stock is 8 and reserved is 3. Expected 5. Subtract reservations from stock, never below zero.",
      );
      const panel = page.locator(".fixes");
      await panel.locator("summary").click();
      async function generate(id) {
        await panel.getByLabel("Open service alert").selectOption(id);
        const reply = page.waitForResponse((r) =>
          r.url().endsWith("/fixes/generate"),
        );
        await panel.getByText("Generate and test fixes").click();
        const response = await reply;
        assert(response.ok(), await response.text());
      }
      if (process.argv.includes("--qa")) {
        const update = async () => {
          revision = commit();
          await click("Refresh index");
          await view
            .getByText(revision.slice(0, 12), { exact: true })
            .waitFor();
          await panel.getByText("Refresh proposals").click();
          await panel
            .getByText(revision.slice(0, 12), { exact: true })
            .waitFor();
        };
        file(
          "synthetic.py",
          "password = " + JSON.stringify("fixture-" + randomUUID()) + "\n",
        );
        await update();
        await generate(incident.id);
        await panel.getByText(/Secret scan flagged/).waitFor();
        console.log("Secret preflight blocked before generation");
        git("rm", "-q", "synthetic.py");
        file(
          "test_contract_guard.py",
          "import unittest\nfrom stock_api import app\nclass Guard(unittest.TestCase):\n    def test_contract_version(self):self.assertTrue(hasattr(app,'v2'))\n",
        );
        await update();
        await generate(incident.id);
        const blocked = await post(base + "fixes", { repository: repo });
        assert.equal(blocked.reviews[0].report.status, "escalated");
        assert(blocked.reviews[0].report.candidates.length >= 1);
        for (const c of blocked.reviews[0].report.candidates) {
          assert(!c.verified);
          assert(
            c.qa.checks.some(
              (r) => r.label === "API contracts" && r.status === "failed",
            ),
          );
        }
        await panel.getByText("Automated QA · Blocked").first().waitFor();
        await panel
          .locator(".qa-report")
          .first()
          .screenshot({ path: ".tools/qa-blocked.png" });
        console.log("Failing contract blocked candidates");
        git("rm", "-q", "test_contract_guard.py");
        await update();
      }
      await generate(unsupported.id);
      await panel.getByText("Escalated for manual review").waitFor();
      console.log("Unsupported changes escalated");
      await generate(incident.id);
      const context = await post(base + "fixes", { repository: repo });
      const review = context.reviews.find((r) => r.case_id === incident.id);
      for (const candidate of review.report.candidates) {
        assert.equal(candidate.qa.digest, candidate.digest);
        assert.equal(candidate.qa.checks.length, 10);
        if (candidate.verified)
          assert(candidate.qa.checks.every((r) => r.status === "passed"));
      }
      console.log("QA report", JSON.stringify(review.report.candidates[0]?.qa));
      assert.equal(review.report.status, "pending");
      assert(review.report.candidates.length >= 2);
      assert(review.report.candidates.some((c) => c.verified));
      await panel.getByText("Awaiting independent approval").waitFor();
      assert.equal(await panel.getByText("Approve candidate").count(), 0);
      assert.equal(git("rev-parse", "HEAD"), revision);
      assert.equal(git("status", "--porcelain"), "");
      const reviewer = await browser.newPage({
        viewport: { width: 1400, height: 1100 },
      });
      await reviewer.goto(origin + "/auth/login");
      assert.equal(new URL(reviewer.url()).hostname, "127.0.0.1");
      await reviewer.locator("#username").fill("north-approver");
      await reviewer
        .locator("#password")
        .fill(
          python(
            "from clientops.dbconfig import credential;print(credential('KC_NORTH_APPROVER'))",
          ),
        );
      await reviewer.locator("#kc-login").click();
      await reviewer.waitForURL(origin + "/**");
      await reviewer.goto(origin + "/#applications");
      await reviewer
        .getByLabel("Application", { exact: true })
        .selectOption({ label: name });
      await reviewer
        .getByLabel("Environment", { exact: true })
        .selectOption("development");
      const reviewPanel = reviewer.locator(".fixes");
      await reviewPanel.locator("summary").click();
      await reviewPanel.getByText("Approve candidate").first().waitFor();
      const qa = reviewPanel
        .locator(".qa-report")
        .filter({ hasText: "Eligible for review" })
        .first();
      assert.equal(await qa.locator("tbody tr").count(), 10);
      await qa.screenshot({ path: ".tools/qa-passed.png" });
      assert.equal(
        await reviewPanel.getByText("Generate and test fixes").count(),
        0,
      );
      const invalid = await reviewer.request.post(
        origin + base + "fixes/review",
        {
          headers: { Origin: origin },
          data: {
            repository: repo,
            revision,
            proposal: review.id,
            incident: incident.id,
            digest: "0".repeat(64),
            decision: "rejected",
          },
        },
      );
      assert.equal(invalid.status(), 409);
      await reviewPanel
        .getByRole("region", { name: "Fix comparison" })
        .first()
        .screenshot({ path: ".tools/fix-24.png" });
      console.log(
        "Independent review visible, invalid digest refused, source untouched",
        name,
        incident.id,
      );
      if (process.argv.includes("--github")) {
        const gh = python(
          "from clientops.github import configuration;print(configuration('north')['GH_CONTEXT'])",
        );
        const svc = await post("/applications/" + app.id + "/services", {
          name: "github-index",
          environment: "development",
          repositories: [gh],
        });
        const indexed = await post(
          "/applications/" + app.id + "/services/" + svc.id + "/code/refresh",
          { repository: gh },
        );
        console.log("GitHub read only", gh, indexed.revision, indexed.changed);
      }
    }
    if (process.argv.includes("--sandbox")) {
      page.setDefaultTimeout(65000);
      const panel = view.getByRole("region", { name: "Repository sandbox" });
      async function run(runtime, expected) {
        await panel.getByLabel("Test runtime").selectOption(runtime);
        const response = page.waitForResponse((r) =>
          r.url().endsWith(base + "sandbox"),
        );
        await panel.getByRole("button", { name: "Run sandbox" }).click();
        const result = await response;
        if (expected === "stale") {
          assert.equal(result.status(), 409);
          await view.getByText(/Revision changed/).waitFor();
          return;
        }
        const outcome = await result.json();
        console.log(
          runtime,
          outcome.status,
          outcome.duration_ms,
          outcome.detail || "",
        );
        assert.equal(outcome.status, expected);
        assert(outcome.cleaned);
        await panel
          .getByText(/Container removed/)
          .first()
          .waitFor();
      }
      async function refresh() {
        const revision = commit();
        await click("Refresh index");
        await view.getByText(revision.slice(0, 12), { exact: true }).waitFor();
        assert.equal(await panel.locator(".run-result").count(), 0);
      }
      await run("python", "no_tests");
      execFileSync(".venv/Scripts/python.exe", [
        "examples/sandbox_fixture.py",
        dir,
      ]);
      file(
        "inventory/stock.py",
        "class Stock:\n    def available(self): return 0\n",
      );
      commit();
      await run("python", "stale");
      await click("Refresh index");
      await view
        .getByText(git("rev-parse", "--short=12", "HEAD"), { exact: true })
        .waitFor();
      await run("python", "tests_failed");
      await panel.getByText(/Test command failed/).waitFor();
      file("wait.test.js", "setTimeout(()=>{},60000)");
      await refresh();
      await run("node", "timed_out");
      git("rm", "-q", "wait.test.js");
      file(
        "inventory/stock.py",
        "class Stock:\n    def available(self): return 4\n",
      );
      await refresh();
      for (const runtime of ["python", "node", "java"])
        await run(runtime, "passed");
      await page.reload();
      await page
        .getByLabel("Application", { exact: true })
        .selectOption({ label: name });
      await page
        .getByLabel("Environment", { exact: true })
        .selectOption("development");
      await page.getByText("Explore code", { exact: true }).click();
      await panel.getByText(/java · Passed/).waitFor();
      assert.equal(await panel.getByText(/· Passed/).count(), 3);
      await panel.screenshot({ path: ".tools/sandbox-23.png" });
      console.log("Sandbox results persisted", name);
    }
  } finally {
    if (readFileSync(approved, "utf8") === config) unlinkSync(approved);
  }
} finally {
  await browser.close();
}
