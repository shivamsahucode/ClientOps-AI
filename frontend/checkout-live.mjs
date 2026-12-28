import { createHmac, randomUUID } from "node:crypto";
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
    name: "Checkout RCA " + Date.now(),
  });
  const path = "/applications/" + app.id + "/telemetry/development/";
  const { token } = await post(path + "rotate");
  try {
    const trace = python(
      "from clientops.checkout_rca import run; print(run(input()))",
      token + "\n",
    );
    console.log("Trace", trace);
    const alerts = await (await page.request.get(origin + "/alerts")).json();
    const alert = alerts.find(
      (a) => a.trace_id === trace && a.service === "commerce-checkout",
    );
    assert(alert);
    const url = origin + "/#case/" + alert.case_id;
    console.log(url);
    const channel = "/applications/" + app.id + "/alerts/development/";
    const support = (title, service, trace_id) =>
      post(channel + "support", {
        title,
        service,
        trace_id,
        event_id: randomUUID(),
      });
    await support("Cannot complete checkout", "commerce-checkout", trace);
    await page.goto(url);
    const panel = page.getByRole("region", { name: "Root cause analysis" });
    await panel.waitFor();
    const text = await panel.textContent();
    assert.equal(await panel.locator("li").count(), 5);
    let position = -1;
    console.log(text);
    for (const expected of [
      "Checkout failed",
      "Payment API returned HTTP 500",
      "Database connection timed out",
      "Connection pool exhausted (1/1 in use)",
      "from 4 to 1",
      "Reduced connection pool capacity after deployment",
    ]) {
      const next = text.indexOf(expected);
      assert(next > position, expected);
      position = next;
    }
    await panel.screenshot({ path: ".tools/checkout-rca.png" });
    const evidence = page.getByRole("region", { name: "Incident evidence" });
    const checkout = await evidence.textContent();
    for (const label of [
      "commerce-checkout → commerce-payment",
      "Cannot complete checkout",
      "Slow database or connection path",
      "1 of 1 retained traces",
    ])
      assert(checkout.includes(label), label);
    await evidence.screenshot({ path: ".tools/checkout-evidence.png" });

    if (process.argv.includes("--full")) {
      const service = "report-worker",
        repo = "demo/report-worker";
      await post("/applications/" + app.id + "/services", {
        name: service,
        environment: "development",
        repositories: [repo],
      });
      await support("Earlier rendering failure", service);
      const github = channel + "github/";
      const { key } = await post(github + "rotate");
      try {
        const now = Date.now();
        async function deploy(letter, age) {
          const data = JSON.stringify({
            deployment_status: {
              state: "success",
              created_at: new Date(now - age).toISOString(),
            },
            deployment: { environment: "development", sha: letter.repeat(40) },
            repository: { full_name: repo },
          });
          const result = await page.request.post(
            origin + "/hooks/north/" + app.id + "/development/github",
            {
              data,
              headers: {
                "x-github-event": "deployment_status",
                "x-hub-signature-256":
                  "sha256=" +
                  createHmac("sha256", key).update(data).digest("hex"),
              },
            },
          );
          assert(result.ok(), "deployment " + result.status());
        }
        await deploy("a", 60000);
        const metrics = await page.request.post(origin + "/v1/metrics", {
          headers: { Authorization: "Bearer " + token },
          data: {
            resourceMetrics: [
              {
                resource: {
                  attributes: [
                    { key: "service.name", value: { stringValue: service } },
                  ],
                },
                scopeMetrics: [
                  {
                    metrics: [
                      ["system.cpu.utilization", 0.95],
                      ["db.client.connection.pending_requests", 3],
                    ].map(([name, asDouble]) => ({
                      name,
                      gauge: {
                        dataPoints: [
                          { asDouble, timeUnixNano: String(now) + "000000" },
                        ],
                      },
                    })),
                  },
                ],
              },
            ],
          },
        });
        assert(metrics.ok());
        const reportTrace = execFileSync(
          process.env.OTEL_PYTHON || ".tools/otel17/Scripts/python.exe",
          ["examples/telemetry/report_demo.py"],
          { input: token + "\n", encoding: "utf8" },
        ).trim();
        const { id } = await support(
          "Reports unavailable",
          service,
          reportTrace,
        );
        const link = origin + "/#case/" + id;
        console.log("Report case", link);
        await page.goto(link);
        await page
          .getByText("Possible release regression", { exact: true })
          .waitFor();
        const report = await evidence.textContent();
        console.log(report);
        for (const label of [
          "1 of 2 retained traces",
          "aaaaaaaaaaaa",
          "Possible resource saturation",
          "Connection contention",
          "Earlier rendering failure",
          "error log",
          "HTTP 503",
        ])
          assert(report.includes(label), label);
        assert(!report.includes("Cannot complete checkout"));
        await evidence.screenshot({ path: ".tools/report-evidence.png" });
        await deploy("b", 30000);
        await page.reload();
        await page
          .getByText("Evidence to reconcile", { exact: true })
          .waitFor();
        const conflict = await evidence.textContent();
        assert(conflict.includes("differs from the failing revision"));
        assert(!conflict.includes("Possible release regression"));
        console.log("Conflicting deployment correctly flagged");
      } finally {
        await post(github + "revoke");
      }
    }
  } finally {
    await post(path + "revoke");
  }
} finally {
  await browser.close();
}
