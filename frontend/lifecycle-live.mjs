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
  await page.locator("#username").fill("north-approver");
  await page
    .locator("#password")
    .fill(
      python(
        "from clientops.dbconfig import credential;print(credential('KC_NORTH_APPROVER'))",
      ),
    );
  await page.locator("#kc-login").click();
  await page.waitForURL(origin + "/**");
  await page.goto(origin + "/#prs");
  await page.locator('a[href^="#prs/"]').first().click();
  const panel = page.getByRole("region", { name: "Pull request lifecycle" });
  if (process.env.CLIENTOPS_READ_WITH_PUBLISHER === "1")
    await panel.getByRole("checkbox").check();
  const response = page.waitForResponse((r) => r.url().endsWith("/lifecycle"));
  await panel.getByText("Refresh GitHub").click();
  const r = await response;
  const data = await r.json();
  assert(r.ok(), r.status() + " " + data.detail);
  await panel.getByText("Last checked", { exact: false }).waitFor();
  await page.reload();
  await panel.getByText(data.head.slice(0, 12), { exact: true }).waitFor();
  await page.getByText("pr synced", { exact: true }).first().waitFor();
  await panel.screenshot({ path: ".tools/lifecycle.png" });
  console.log(data.state, data.review, data.ci, data.gaps, data.invalidated);
  if (
    process.env.CLIENTOPS_REPLAY === "1" &&
    data.state === "draft" &&
    !data.invalidated
  ) {
    const [, incident, patch] = new URL(page.url()).hash.split("/");
    const frames = JSON.parse(
      execFileSync(
        ".venv/Scripts/python.exe",
        ["tests/lifecycle_replay.py", incident, patch],
        { encoding: "utf8", env: { ...process.env, PYTHONPATH: "." } },
      ),
    );
    const detail = origin + "/incidents/" + incident + "/patches/" + patch;
    let index = 0;
    await page.route(detail, async (route) => {
      const response = await route.fetch();
      await route.fulfill({
        response,
        json: { ...(await response.json()), lifecycle: frames[index] },
      });
    });
    await page.route(detail + "/lifecycle", async (route) => {
      const payload = route.request().postDataJSON();
      if (index === 2)
        assert.equal(payload.verified_target, frames[index].target);
      index++;
      await route.fulfill({ json: frames[index] });
    });
    await page.reload();
    await panel.getByText(/Review .*changes requested/).waitFor();
    await panel.getByText(/alice.*comment/).waitFor();
    await panel.getByText("Refresh GitHub").click();
    await panel.getByText("closed", { exact: true }).waitFor();
    await panel.getByText("Refresh GitHub").click();
    await panel.getByPlaceholder("Retest record ID").fill("demo-26");
    await panel.getByText("Confirm checkout passed after deployment").click();
    await panel.getByText(/Checkout verified/).waitFor();
    await panel.getByText("Refresh GitHub").click();
    await panel.getByText(/Approval invalidated/).waitFor();
    await page.unrouteAll({ behavior: "wait" });
    await page.reload();
    await panel.getByText("draft", { exact: true }).waitFor();
    console.log("Rollback replay passed and real draft restored");
  }
} finally {
  await browser.close();
}
