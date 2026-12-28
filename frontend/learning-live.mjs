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
  const panel = page.getByRole("region", { name: "Incident learning" });
  const create = async () => {
    const { id } = await post("/incidents", {
      ticket:
        "Synthetic checkout regression after release config " + Date.now(),
      scenario: "release",
    });
    await post("/incidents/" + id + "/investigate", {});
    for (let i = 0; i < 60; i++) {
      const doc = await (
        await page.request.get(origin + "/incidents/" + id)
      ).json();
      if (doc.status === "reviewed") break;
      assert.notEqual(doc.status, "failed");
      await page.waitForTimeout(1000);
    }
    await page.goto(origin + "/#case/" + id);
    await panel.getByText(/Review diagnosis .*release config/).waitFor();
    return id;
  };
  page.on("response", (r) => {
    if (r.url().includes("learning") && !r.ok())
      console.log(r.status(), r.url());
  });
  let second = process.env.CLIENTOPS_COMPARE_CASE;
  if (!second) {
    const first = await create();
    const path = "/incidents/" + first + "/learning";
    const state = await (await page.request.get(origin + path)).json();
    const save = async () => {
      const response = page.waitForResponse(
        (r) => r.url().endsWith("/learning") && r.request().method() === "POST",
      );
      await panel.getByText("Save feedback").click();
      const r = await response;
      assert(r.ok(), "Save " + r.status());
      return (await r.json()).id;
    };
    const solution =
      "Synthetic exercise only. Verify the release configuration against the known good fixture.";
    await panel.getByText(/Review diagnosis/).click();
    await panel.getByLabel("Diagnosis assessment").selectOption("incorrect");
    await panel
      .getByLabel("Correct diagnosis")
      .selectOption("insufficient_evidence");
    await panel
      .getByLabel("Supporting evidence")
      .fill("Temporary synthetic counterexample for correction testing.");
    await save();
    await panel
      .getByText(/Latest human assessment .*insufficient evidence/)
      .waitFor();
    await page.reload();
    await panel.getByText(/Review diagnosis/).click();
    await panel
      .getByLabel("Supporting evidence")
      .fill(
        "Release fixture confirmed by config trace, version delta and configuration change.",
      );
    await panel.getByLabel(/Successful solution/).fill(solution);
    await panel.getByLabel("Retest record ID").fill("DEMO-28-A");
    const original = await save();
    await panel
      .getByText(/Retest DEMO-28-A/)
      .first()
      .waitFor();
    const stale = await page.request.post(origin + path, {
      headers: { Origin: origin },
      data: {
        version: state.version,
        correct: true,
        explanation: "Old version",
      },
    });
    assert.equal(stale.status(), 409);
    second = await create();
    const source = panel
      .locator(".entry")
      .filter({ has: page.locator('a[href="#case/' + first + '"]') });
    await source.getByText("Reuse solution").click();
    await panel.getByText(/Review diagnosis/).click();
    assert.equal(
      await panel.getByLabel(/Successful solution/).inputValue(),
      solution,
    );
    await panel
      .getByLabel("Supporting evidence")
      .fill(
        "Second synthetic run independently reproduced the release fixture.",
      );
    await panel.getByLabel("Retest record ID").fill("DEMO-28-B");
    await save();
    await page.reload();
    await panel
      .getByText(/Retest DEMO-28-B/)
      .first()
      .waitFor();
    assert.equal(
      (
        await (
          await page.request.get(origin + "/incidents/" + second + "/learning")
        ).json()
      ).current.reused,
      original,
    );
    await panel.screenshot({ path: ".tools/learning.png" });
  }
  assert(/^[a-f0-9]{32}$/.test(second));
  const alert = process.env.CLIENTOPS_LEARNING_ALERT;
  if (alert) {
    assert(/^[a-f0-9]{32}$/.test(alert));
    await page.goto(origin + "/#case/" + alert);
    await panel
      .getByText(
        /Review diagnosis .*Reduced connection pool capacity after deployment/,
      )
      .waitFor();
    console.log("Verified checkout alert diagnosis");
  }
  await page.goto(origin + "/#evaluations");
  const dataset = page.getByRole("region", { name: "Workspace learning" });
  const row = dataset
    .locator("tr")
    .filter({ has: page.locator('a[href="#case/' + second + '"]') });
  const runModel = async () => {
    const pending = page.waitForResponse(
      (r) =>
        r.url().includes("/dashboard/learning/") &&
        r.request().method() === "POST",
      { timeout: 105000 },
    );
    await row.getByText("Compare locally").click();
    const response = await pending;
    assert(response.ok(), "Model replay failed " + response.status());
  };
  await runModel();
  await row.getByText(/llama3.2/).waitFor({ timeout: 105000 });
  await page.reload();
  await row.getByText(/llama3.2/).waitFor();
  await dataset.getByLabel("Local model").selectOption("qwen3.5:9b");
  await runModel();
  await row.getByText(/qwen3.5/).waitFor({ timeout: 105000 });
  await dataset.screenshot({ path: ".tools/learning-dataset.png" });
  console.log(second, await row.innerText());
  for (const user of ["north-support", "south-investigator"]) {
    const other = await browser.newPage();
    await other.goto(origin + "/auth/login");
    assert.equal(new URL(other.url()).hostname, "127.0.0.1");
    await other.locator("#username").fill(user);
    const name = "KC_" + user.toUpperCase().replace("-", "_");
    await other
      .locator("#password")
      .fill(
        python(
          "from clientops.dbconfig import credential;print(credential('" +
            name +
            "'))",
        ),
      );
    await other.locator("#kc-login").click();
    await other.waitForURL(origin + "/**");
    const response = await other.request.get(
      origin + "/incidents/" + second + "/learning",
    );
    assert.equal(response.status(), user === "north-support" ? 403 : 404);
    assert.equal(
      (await other.request.get(origin + "/dashboard/learning")).status(),
      403,
    );
    console.log("Access limited for", user);
    await other.close();
  }
} finally {
  await browser.close();
}
