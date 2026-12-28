import { chromium } from "playwright-core";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
const { launch, users, origin, rounds, pause, recovery, observations } =
  JSON.parse(readFileSync(0, "utf8"));
const root = origin;
const browser = await chromium.launch({
  executablePath:
    process.env.CHROME_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
const login = async (name, password) => {
  const page = await browser.newPage({
    ignoreHTTPSErrors: true,
    viewport: { width: 1360, height: 960 },
  });
  page.setDefaultTimeout(12000);
  await page.goto(origin + "/auth/login");
  assert.equal(new URL(page.url()).origin, root);
  await page.locator("#username").fill(name);
  await page.locator("#password").fill(password);
  await page.locator("#kc-login").click();
  assert.equal(new URL(page.url()).origin, root);
  return page;
};
async function onboard({ name, password }) {
  const first = await login(name, password);
  await first.locator("#totp").waitFor();
  const secret = await first.locator('input[name="totpSecret"]').inputValue();
  const code = () =>
    execFileSync(
      process.platform === "win32" ? ".venv/Scripts/python.exe" : "python3",
      [
        "-c",
        "import sys,time;from cryptography.hazmat.primitives.twofactor.totp import TOTP;from cryptography.hazmat.primitives.hashes import SHA1;print(TOTP(sys.stdin.buffer.read(),6,SHA1(),30).generate(time.time()).decode())",
      ],
      { input: secret, encoding: "utf8" },
    ).trim();
  await first.locator("#totp").fill(code());
  await first.locator("#userLabel").fill("Local test");
  await first.locator("#kc-login, #saveTOTPBtn").first().click();
  await first.waitForURL(origin + "/");
  const page = first;
  const sid = (await page.context().cookies()).find(
    (c) => c.name === "clientops",
  );
  assert(sid?.secure && sid.httpOnly);
  await page.getByText("New organization", { exact: true }).click();
  await page
    .getByLabel("Organization name")
    .fill("HTTPS pilot " + name.slice(-12));
  await page.getByLabel("Workspace name").fill("Platform operations");
  await page.getByText("Create organization", { exact: true }).click();
  await page.locator('nav a[href="#incidents"]').waitFor();
  return page;
}
try {
  if (launch) {
    const { testLaunch } = await import("./launch-live.mjs");
    await testLaunch(browser, origin, () => Promise.all(users.map(onboard)));
  } else if (observations) {
    const { pilots } = await import("./pilots-live.mjs");
    await pilots(await onboard(users[0]), origin, observations);
  } else if (rounds) {
    const { capacity } = await import("./capacity-live.mjs");
    await capacity(
      await Promise.all(users.map(onboard)),
      origin,
      rounds,
      pause,
      recovery,
    );
  } else {
    const page = await onboard(users[0]);
    const created = await page.request.post(origin + "/incidents", {
      headers: { Origin: origin },
      data: { scenario: "release", ticket: "Self-hosted release verification" },
    });
    assert(created.ok(), String(created.status()));
    const { id } = await created.json();
    await page.goto(origin + "/#case/" + id);
    await page.getByText("Start investigation", { exact: true }).click();
    for (let i = 0; i < 75; i++) {
      const result = await (
        await page.request.get(origin + "/incidents/" + id)
      ).json();
      if (result.status === "reviewed") {
        assert.equal(result.result.review.verdict, "release_config");
        console.log("Temporal investigation reviewed", id);
        break;
      }
      if (result.status === "failed" || i === 74)
        throw Error("Investigation " + result.status);
      await page.waitForTimeout(1000);
    }
    await page.reload();
    await page
      .getByText("Self-hosted release verification", { exact: true })
      .first()
      .waitFor();
    await page.screenshot({ path: ".tools/selfhost31.png" });
    if (process.env.CLIENTOPS_TEST_LOCAL_LLM === "1") {
      const ask = async (path, data) => {
        const res = await page.request.post(origin + path, {
          headers: { Origin: origin },
          data,
          timeout: 105000,
        });
        assert(res.ok(), path + " " + res.status());
        return res.json();
      };
      await ask("/knowledge", {
        title: "Release checks",
        body: "The required release verification code is BLUEBIRD.",
      });
      const answer = await ask("/knowledge/ask", {
        question: "What is the required release verification code?",
        generate: true,
      });
      assert.equal(answer.status, "answered");
      assert(answer.answer.toUpperCase().includes("BLUEBIRD"));
      assert(answer.citations.includes(1));
      console.log("Verified local model and scoped knowledge citation");
    }
    await page.locator('nav a[href="#analytics"]').click();
    await page.getByRole("region", { name: "Management report" }).waitFor();
    assert.equal(
      await page.locator(".cards30 strong").first().innerText(),
      "1",
    );
    console.log(
      "Verified HTTPS, MFA, secure session, organization onboarding, worker and dashboard analytics",
    );
  }
} finally {
  await browser.close();
}
