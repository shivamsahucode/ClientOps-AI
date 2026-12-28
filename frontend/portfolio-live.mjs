import { chromium } from "playwright-core";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join } from "node:path";

const remote = process.argv[2] === "local" ? undefined : process.argv[2];
let server;
if (!remote) {
  server = createServer(async (req, res) => {
    const path = req.url.split("?")[0];
    if (!/^\/clientops-demo\/[\w.-]*$/.test(path)) {
      res.writeHead(404).end();
      return;
    }
    const file = path.split("/").pop() || "index.html";
    try {
      const buf = await readFile(join(process.argv[3] || ".tools/pages35", file));
      const mime = {
        ".txt": "text/plain",
        ".js": "text/javascript",
        ".html": "text/html",
        ".css": "text/css",
        ".woff2": "font/woff2",
        ".webm": "video/webm",
        ".svg": "image/svg+xml",
      }[extname(file)];
      res.writeHead(200, {
        "Content-Type": mime,
        "Content-Length": buf.length,
      });
      res.end(buf);
    } catch {
      res.writeHead(404).end();
    }
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
}
const url =
  remote || "http://127.0.0.1:" + server.address().port + "/clientops-demo/";
const browser = await chromium.launch({
  executablePath:
    process.env.CHROME_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
});
try {
  const p = await browser.newPage({ viewport: { width: 1360, height: 960 } });
  const errors = [];
  p.on("pageerror", (e) => errors.push(String(e)));
  p.on("response", (r) => {
    if (r.status() >= 400) errors.push(r.status() + " " + r.url());
  });
  p.on("request", (r) => {
    if (!r.url().startsWith(url) || r.method() !== "GET") errors.push(r.url());
  });
  p.setDefaultTimeout(12000);
  const click = (name) => p.getByRole("button", { name, exact: true }).click();
  const fit = async () =>
    assert(
      await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      "horizontal overflow",
    );
  assert.equal((await p.goto(url)).status(), 200);
  await p.locator(".map").waitFor();
  await p.evaluate(() => document.fonts.ready);
  await p.screenshot({ path: ".tools/portfolio35.png", fullPage: true });
  await p.locator('nav a[href="#repair"]').click();
  await p.locator("#duration").waitFor();
  await p.reload();
  const compare = async (before, after) => {
    assert.equal(await p.locator("#original").textContent(), before);
    assert.equal(await p.locator("#patched").textContent(), after);
  };
  await compare("-1 seconds", "-1 second");
  await p.locator('[data-ms="-90000"]').click();
  await compare("-1 minutes", "-1 minute");
  await p.locator('[data-ms="1500"]').click();
  await compare("2 seconds", "2 seconds");
  await p.fill("#duration", "-129600000");
  await compare("-1 days", "-1 day");
  for (const invalid of ["", "1000000001", "1.5"]) {
    await p.fill("#duration", invalid);
    await compare("—", "—");
  }
  await p.locator('[data-ms="-1500"]').click();
  for (const label of ["Run 88 checks", "Run again"]) {
    await click(label);
    assert.deepEqual(await p.locator(".score36 span:nth-child(2)").allTextContents(), ["44 / 48", "40 / 40"]);
    assert.deepEqual(await p.locator(".score36 strong").allTextContents(), ["48 / 48", "40 / 40"]);
  }
  await p.locator(".outcomes36 summary").first().click();
  assert(await p.getByText(/No proposal passed/).isVisible());
  assert((await p.request.get(url + "ms-LICENSE.txt")).ok());
  console.log("Repair lab passed, original 84/88 and patched 88/88");
  await p.screenshot({ path: ".tools/portfolio36.png", fullPage: true });
  for (const width of [320, 375, 768, 1360]) {
    await p.setViewportSize({ width, height: 960 });
    await fit();
  }
  await p.locator('nav a[href="#investigation"]').click();
  await p.locator(".map").waitFor();
  for (let i = 0; i < 4; i++) {
    await p.getByLabel("Switch incident").selectOption(String(i));
    await p.locator("summary").click();
    assert.equal(await p.locator(".log").count(), 3);
    await p.locator('[data-stage="4"]').click();
    await click("Go to tests");
    assert.equal(await p.locator('[data-action="approve"]').count(), 0);
    await click("Reset");
    await click("Explore agent analysis");
    assert.equal(await p.locator(".log").count(), 4);
    await click("Inspect patch");
    assert.notEqual(
      await p.locator(".minus").innerText(),
      await p.locator(".plus").innerText(),
    );
    await click("Open regression tests");
    await click("Run simulated tests");
    await click("Review change");
    await click(i % 2 ? "Request changes" : "Approve mock draft");
    await p
      .getByText(
        i % 2 ? "Changes requested locally" : "Mock draft approved locally",
      )
      .waitFor();
    await click("Start over");
  }
  console.log("All four scenarios, QA gates and both decisions passed");
  await p.setViewportSize({ width: 375, height: 812 });
  await p.getByLabel("Switch incident").selectOption("0");
  await p.screenshot({ path: ".tools/portfolio35-mobile.png", fullPage: true });
  for (let i = 0; i < 5; i++) {
    await p.locator('[data-stage="' + i + '"]').click();
    await fit();
  }
  await p.getByText("Analytics", { exact: true }).click();
  for (let i = 0; i < 3; i++) {
    await p.getByLabel("Workload").selectOption(String(i));
    await fit();
    assert.equal(
      await p.locator("meter").nth(1).getAttribute("value"),
      ["4670", "8223", "6469"][i],
    );
  }
  await p.getByText("Architecture", { exact: true }).click();
  await fit();
  await click("Watch demo");
  for (const title of ["Company setup", "Incident review"]) {
    await click(title);
    await p.waitForFunction(
      () => document.querySelector("video").currentTime > 0.25,
    );
    await fit();
  }
  await click("Close videos");
  assert(await p.locator("video").evaluate((v) => v.paused));
  assert.deepEqual(errors, []);
  console.log(
    "Mobile, analytics, architecture, video playback and same-origin GET-only checks passed",
    url,
  );
} finally {
  await browser.close();
  server?.close();
}
