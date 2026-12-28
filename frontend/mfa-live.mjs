import { chromium } from "playwright-core";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
const { name, password, root } = JSON.parse(readFileSync(0, "utf8"));
const origin = "http://127.0.0.1:8000";
const browser = await chromium.launch({
  executablePath:
    process.env.CHROME_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
const login = async () => {
  const page = await browser.newPage();
  page.setDefaultTimeout(12000);
  await page.goto(origin + "/auth/login");
  assert.equal(new URL(page.url()).origin, root);
  await page.locator("#username").fill(name);
  await page.locator("#password").fill(password);
  await page.locator("#kc-login").click();
  assert.equal(new URL(page.url()).origin, root);
  return page;
};
try {
  const first = await login();
  await first.locator("#totp").waitFor();
  const secret = await first.locator('input[name="totpSecret"]').inputValue();
  const code = () =>
    execFileSync(
      ".venv/Scripts/python.exe",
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
  await first.close();
  const second = await login();
  await second.locator("#otp").waitFor();
  await second.waitForTimeout(31000 - (Date.now() % 30000));
  await second.locator("#otp").fill(code());
  await second.locator("#kc-login").click();
  await second.waitForURL(origin + "/");
  console.log(
    "Disposable Keycloak enrollment and fresh two-factor sign-in passed",
  );
} finally {
  await browser.close();
}
