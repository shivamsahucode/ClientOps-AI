import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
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
  assert.equal((await page.request.get(origin + "/repair-lab")).status(), 401);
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
  await page.locator('nav a[href="#repair-lab"]').click();
  const lab = page.getByRole("region", { name: "Autonomous repair lab" });
  const endpoint = origin + "/repair-lab";
  const send = (payload) =>
    page.request.post(endpoint, { data: payload, headers: { Origin: origin } });
  assert.equal((await send({ package: "not-a-package" })).status(), 422);
  const targets = process.argv.slice(2);
  const verifyOnly = targets[0] === "--verify";
  if (verifyOnly) targets.shift();
  for (const name of targets.length
    ? targets
    : ["ms", "bytes-3.1.0", "bytes", "postgres-date", "postgres-date-1.0.4"]) {
    await lab.getByLabel("Package release").selectOption(name);
    if (!verifyOnly) {
      const request = page.waitForResponse(
        (r) => r.request().method() === "POST" && r.url() === endpoint,
      );
      await lab.getByRole("button", { name: "Run experiment" }).click();
      assert.equal((await request).status(), 202);
      assert.equal((await send({ package: name })).status(), 409);
      console.log("Started", name);
    }
    for (let i = 0; i < 700; i++) {
      await page.waitForTimeout(2000);
      const r = await page.request.get(endpoint);
      assert.equal(r.status(), 200);
      const data = await r.json();
      if (data.active) {
        assert(i < 699, "Experiment timed out");
        continue;
      }
      const report = data.reports.find((r) => r.package === name);
      console.log(
        name,
        report.status,
        report.example,
        report.attempts,
        report.runs?.length,
      );
      assert(
        ["pending_review", "escalated", "no_failure"].includes(report.status),
      );
      await page.reload();
      await lab.getByLabel("Package release").selectOption(name);
      if (report.status === "pending_review") {
        assert.equal(report.runs.at(-1).label, "Held-out cases");
        assert.equal(report.runs.at(-1).status, "passed");
        assert.equal(await lab.locator("pre").textContent(), report.diff);
        const pendingDownload = page.waitForEvent("download");
        await lab.getByText("Download candidate for review").click();
        const download = await pendingDownload;
        const file = await readFile(await download.path());
        assert.equal(
          createHash("sha256").update(file).digest("hex"),
          report.patch_id,
        );
        assert.equal(file.toString(), report.diff);
        await download.saveAs(".tools/lab36/" + name + "/candidate.patch");
      } else
        assert.equal(
          await lab.getByText("Download candidate for review").count(),
          0,
        );
      await lab.screenshot({ path: ".tools/lab36/" + name + "/dashboard.png" });
      break;
    }
  }
} finally {
  await browser.close();
}
