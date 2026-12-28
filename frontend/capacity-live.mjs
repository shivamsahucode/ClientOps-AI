import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { setTimeout as sleep } from "node:timers/promises";

const compose = (...args) =>
  execFileSync(
    "docker",
    [
      "compose",
      "--env-file",
      "deploy/state/env",
      "-f",
      "deploy/compose.yaml",
      ...args,
    ],
    { timeout: 90000, encoding: "utf8" },
  );
function stats() {
  const ids = compose("ps", "-q").trim().split(/\s+/);
  console.log(
    execFileSync(
      "docker",
      [
        "stats",
        "--no-stream",
        "--format",
        "{{.Name}} {{.CPUPerc}} {{.MemUsage}}",
        ...ids,
      ],
      { encoding: "utf8", timeout: 30000 },
    ),
  );
}
function summary(a) {
  const sorted = [...a].sort((x, y) => x - y);
  return {
    n: a.length,
    p50: sorted[Math.ceil(0.5 * a.length) - 1],
    p95: sorted[Math.ceil(0.95 * a.length) - 1],
    max: sorted.at(-1),
  };
}
export async function capacity(pages, origin, rounds, pause, recovery) {
  const all = (fn) => Promise.all(pages.map(fn));
  const reads = [],
    times = [];
  async function call(p, path, data, status = 200) {
    const start = Date.now();
    const r = data
      ? await p.request.post(origin + path, {
          headers: { Origin: origin },
          data,
        })
      : await p.request.get(origin + path);
    assert.equal(r.status(), status, path + " " + r.status());
    if (path === "/dashboard") reads.push(Date.now() - start);
    return r.json();
  }
  const asset = await pages[0]
    .locator('script[src*="/_next/static/"]')
    .first()
    .getAttribute("src");
  assert.match(
    (await pages[0].request.get(new URL(asset, origin).href)).headers()[
      "cache-control"
    ],
    /max-age=3600/,
  );
  const apps = await all((p) =>
    call(p, "/applications", { name: "Capacity sample" }),
  );
  assert.equal(new Set(apps.map((a) => a.id)).size, pages.length);
  const tenants = await all((p) => call(p, "/dashboard"));
  assert.equal(new Set(tenants.map((t) => t.tenant)).size, pages.length);
  for (let i = 0; i < rounds; i++) {
    const outage = recovery && i === 0;
    if (outage) compose("stop", "worker");
    const cases = await all((p) =>
      call(
        p,
        "/incidents",
        { scenario: "release", ticket: "Capacity run " + (i + 1) },
        201,
      ),
    );
    const path = (j) => "/incidents/" + cases[j].id;
    if (pages.length > 1)
      await all((p, j) => call(p, path((j + 1) % pages.length), null, 404));
    const start = Date.now();
    await all((p, j) => call(p, path(j) + "/investigate", {}, 202));
    if (outage) {
      await sleep(1000);
      await all(async (p, j) =>
        assert.equal((await call(p, path(j))).status, "new"),
      );
      compose("up", "-d", "--no-deps", "--scale", "worker=2", "worker");
    }
    const finished = await all(async (p, j) => {
      for (let k = 0; k < 150; k++) {
        const c = await call(p, path(j));
        if (c.status === "reviewed") {
          assert.equal(c.result.review.verdict, "release_config");
          return Date.now() - start;
        }
        assert.notEqual(c.status, "failed");
        await sleep(500);
      }
      throw Error("Queue did not drain");
    });
    if (!outage) times.push(...finished);
    await all(async (p, j) => {
      const d = await call(p, "/dashboard");
      assert.equal(d.tenant, tenants[j].tenant);
      assert.equal(d.totals.reviewed, i + 1);
    });
    console.log(
      JSON.stringify({
        round: i + 1,
        outage,
        finished,
        steadyMs: summary(times),
        dashboardMs: summary(reads),
      }),
    );
    if (i === 0 || i === rounds - 1 || i % 10 === 0) stats();
    if (i + 1 < rounds) await sleep(pause * 1000);
  }
  await all(async (p) => {
    await p.locator('nav a[href="#analytics"]').click();
    await p.getByRole("region", { name: "Management report" }).waitFor();
    assert.equal(
      await p.locator(".cards30 strong").first().innerText(),
      String(rounds),
    );
  });
  console.log(
    "Verified isolated dashboard totals for",
    pages.length,
    "organizations",
  );
}
