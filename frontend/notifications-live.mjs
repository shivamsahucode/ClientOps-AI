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
  const app = await post("/applications", {
    name: "Notification demo " + Date.now(),
  });
  const { id } = await post(
    "/applications/" + app.id + "/alerts/development/support",
    {
      title: "Cannot complete checkout",
      service: "commerce-checkout",
      event_id: randomUUID(),
    },
  );
  const team = "Payments " + Date.now();
  const endpoint = "/incidents/" + id + "/triage";
  await page.goto(origin + "/#case/" + id);
  await page.getByLabel("Assign team", { exact: true }).fill(team);
  const assigned = page.waitForResponse((r) => r.url() === origin + endpoint);
  await page.getByRole("button", { name: "Assign team" }).click();
  assert((await assigned).ok());
  const feed = page.getByRole("dialog", { name: "Notifications" });
  const open = () =>
    page.getByRole("button", { name: "Notifications", exact: true }).click();
  await open();
  const item = feed.locator("section").filter({ hasText: team }).first();
  await item.waitFor({ timeout: 26000 });
  assert.equal(await item.getAttribute("data-unread"), "true");
  await item.getByText("Customer response draft").click();
  assert((await item.locator("textarea").inputValue()).includes("report"));
  await feed.screenshot({ path: ".tools/notifications.png" });
  const read = page.waitForResponse((r) =>
    r.url().endsWith("/notifications/read"),
  );
  await item.getByText("Mark read", { exact: true }).click();
  assert((await read).ok());
  await page.reload();
  await open();
  await item.waitFor();
  assert.equal(await item.getAttribute("data-unread"), "false");
  await item.getByRole("link").click();
  assert(page.url().endsWith("#case/" + id));
  await post(endpoint, { action: "acknowledge" });
  await post(endpoint, { action: "resolve" });
  const notices = await (
    await page.request.get(origin + "/notifications")
  ).json();
  const events = notices.items.filter((n) => n.case === id);
  assert.deepEqual(
    events.map((n) => n.title),
    [
      "Incident resolved",
      "Incident acknowledged",
      "Incident assigned",
      "Alert received",
    ],
  );
  assert(events[0].draft.includes("resolved"));
  const port = python(
    "from clientops.dbconfig import setting; print(setting('MAILPIT_PORT','18025'))",
  );
  assert(/^\d+$/.test(port));
  for (let i = 0; i < 20; i++) {
    const r = await fetch(
      "http://127.0.0.1:" + port + "/api/v1/search?query=" + id,
    );
    const mails = (await r.json()).messages;
    if (mails.length === 4) {
      assert(mails.some((m) => m.Subject.includes("Incident assigned")));
      console.log(
        "Verified dashboard, personal read state, response drafts and four Mailpit messages",
        id,
      );
      break;
    }
    if (i === 19) throw Error("Mailpit messages: " + mails.length);
    await page.waitForTimeout(1000);
  }
  for (const user of [
    "north-approver",
    "north-support",
    "south-investigator",
  ]) {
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
    const response = await other.request.get(origin + "/notifications");
    assert(response.ok(), user + " " + response.status());
    const rows = (await response.json()).items;
    if (user.startsWith("south")) assert(!rows.some((n) => n.case === id));
    else {
      assert(
        rows.find((n) => n.case === id && n.title === "Incident assigned")
          ?.unread,
      );
      const restricted = (n) =>
        /approval requested|review escalated/.test(n.title);
      if (user === "north-support") assert(!rows.some(restricted));
      else if (notices.items.some(restricted)) {
        await other
          .getByRole("button", { name: "Notifications", exact: true })
          .click();
        await other
          .getByRole("link", { name: /approval requested|review escalated/ })
          .first()
          .waitFor();
      }
    }
    console.log("Verified", user);
    await other.close();
  }
} finally {
  await browser.close();
}
