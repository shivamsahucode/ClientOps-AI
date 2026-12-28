import { readFileSync } from "node:fs";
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
  const signIn = async (page, user) => {
    await page.goto(origin + "/auth/login");
    assert.equal(new URL(page.url()).hostname, "127.0.0.1");
    await page.locator("#username").fill(user);
    await page
      .locator("#password")
      .fill(
        python(
          "from clientops.dbconfig import credential;print(credential('" +
            ("KC_" + user.toUpperCase().replace("-", "_")) +
            "'))",
        ),
      );
    await page.locator("#kc-login").click();
    await page.waitForURL(origin + "/**");
  };
  await signIn(page, "north-admin");
  const get = async (days) => {
    const res = await page.request.get(
      origin + "/dashboard/analytics?days=" + days,
    );
    assert(res.ok(), "Report HTTP " + res.status());
    return res.json();
  };
  const post = async (path, data) => {
    const res = await page.request.post(origin + path, {
      data,
      headers: { Origin: origin },
    });
    assert(res.ok(), path + " " + res.status());
    return res.json();
  };
  const before = await get(30);
  if (process.env.CLIENTOPS_ANALYTICS_DEMO === "1") {
    const app = await post("/applications", {
      name: "Analytics demo " + Date.now(),
    });
    const { id } = await post(
      "/applications/" + app.id + "/alerts/development/support",
      {
        title: "Synthetic missing trace",
        service: "demo-reporting",
        event_id: String(Date.now()),
      },
    );
    const base = "/incidents/" + id;
    await post(base + "/agents", {});
    await page.goto(origin + "/#case/" + id);
    for (let i = 0; i < 30; i++) {
      const detail = await (
        await page.request.get(origin + base + "/alert")
      ).json();
      if (detail.ai_job?.status === "insufficient") break;
      await page.waitForTimeout(1000);
    }
    const open = await get(30);
    assert.equal(open.volume.total, before.volume.total + 1);
    assert.equal(open.volume.resolved, before.volume.resolved);
    assert.equal(open.volume.abstained, before.volume.abstained + 1);
    await post(base + "/triage", { action: "acknowledge" });
    await post(base + "/triage", { action: "resolve" });
    assert.equal((await get(30)).volume.resolved, before.volume.resolved + 1);
    console.log("Verified live intake, abstention and resolution", id);
  }
  const report = page.getByRole("region", { name: "Management report" });
  await page.goto(origin + "/#analytics");
  const selection = report.getByLabel("Reporting period");
  for (const n of [7, 90, 30]) {
    const wait = page.waitForResponse((r) =>
      r.url().endsWith("/dashboard/analytics?days=" + n),
    );
    await selection.selectOption(String(n));
    const res = await wait;
    const data = await res.json();
    assert.equal(data.daily.length, n);
    assert.equal(
      data.daily.reduce((s, r) => s + r.total, 0),
      data.volume.total,
    );
    assert.equal(
      data.daily.reduce((s, r) => s + r.resolved, 0),
      data.volume.resolved,
    );
    await report
      .locator(".bars30 svg")
      .nth(n - 1)
      .waitFor();
  }
  const d = await get(30);
  assert.equal(
    await report.locator(".cards30 strong").first().innerText(),
    String(d.volume.total),
  );
  const assumptions = report.locator("input");
  await assumptions.first().fill("15");
  await assumptions.last().fill("0");
  await report
    .getByText((d.runs.cases / 4).toFixed(2), { exact: true })
    .waitFor();
  await report.getByText("INR 0.00", { exact: true }).waitFor();
  const pending = page.waitForEvent("download");
  await report.getByText("Export CSV").click();
  const csv = await pending;
  await csv.saveAs(".tools/analytics.csv");
  const data = readFileSync(".tools/analytics.csv", "utf8");
  assert(data.includes('"Total incidents","' + d.volume.total + '"'));
  assert(data.includes('"AI abstention"'));
  assert(!data.includes("Synthetic missing trace"));
  await page.evaluate(() => {
    window.print = () => (document.documentElement.dataset.printed = "true");
  });
  await report.getByText("Save as PDF").click();
  assert.equal(await page.locator("html").getAttribute("data-printed"), "true");
  await page.evaluate(() => document.fonts.ready);
  await page.pdf({
    path: ".tools/analytics.pdf",
    printBackground: true,
    preferCSSPageSize: true,
  });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: ".tools/analytics.png" });
  await page.setViewportSize({ width: 390, height: 844 });
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
    "Mobile overflow",
  );
  assert.equal(
    (await page.request.get(origin + "/dashboard/analytics?days=91")).status(),
    422,
  );
  for (const user of ["north-support", "north-auditor", "south-investigator"]) {
    const other = await browser.newPage();
    await signIn(other, user);
    const r = await other.request.get(origin + "/dashboard/analytics");
    assert.equal(r.status(), user === "north-auditor" ? 200 : 403);
    if (r.ok()) assert.equal((await r.json()).volume.total, d.volume.total);
    await other.close();
  }
  console.log(
    "Verified exports, filters, mobile, roles",
    d.volume,
    d.patches,
    d.approval,
  );
} finally {
  await browser.close();
}
