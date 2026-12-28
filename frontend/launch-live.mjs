import assert from "node:assert/strict";

export async function testLaunch(browser, origin, onboard) {
  const landing = await browser.newPage({
    ignoreHTTPSErrors: true,
    viewport: { width: 1360, height: 940 },
  });
  await landing.goto(origin + "/");
  await landing.locator('a[href="/launch"]').click();
  await landing
    .getByRole("heading", { name: "Find the cause behind a failed request." })
    .waitFor();
  await landing.screenshot({ path: ".tools/landing34.png" });
  assert.equal(
    (await landing.request.get(origin + "/product-feedback")).status(),
    401,
  );
  assert.equal(
    (await landing.request.get(origin + "/launch/invalid.webm")).status(),
    404,
  );
  for (const video of await landing.locator("video").all()) {
    await video.evaluate(async (v) => {
      v.muted = true;
      await v.play();
    });
    await landing.waitForFunction(
      (v) => v.currentTime > 0.3 && v.videoWidth === 1360,
      await video.elementHandle(),
    );
    await video.evaluate((v) => v.pause());
  }
  assert.equal(await landing.locator("video").count(), 2);
  await landing.setViewportSize({ width: 375, height: 800 });
  for (const detail of await landing.locator("details").all())
    await detail.evaluate((d) => (d.open = true));
  assert(
    await landing.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await landing.close();
  console.log(
    "Launch page, both videos, mobile layout and anonymous restrictions passed",
  );
  const [p, other] = await onboard();
  await p.getByRole("link", { name: "Company setup" }).click();
  const setup = p.getByRole("region", { name: "Company setup" });
  await setup.getByLabel("Application name").fill("Pilot Store");
  await setup.getByText("Save application").click();
  await setup.getByLabel("Staging service name").fill("payments-api");
  await setup.getByText("Save service").click();
  await setup.getByText("Create sample incident").waitFor();
  await p.reload();
  await setup.getByLabel("Resume setup").selectOption({ label: "Pilot Store" });
  await setup.getByText("Create sample incident").click();
  await p.getByText("Start investigation", { exact: true }).click();
  const id = p.url().split("/").at(-1);
  for (let i = 0; i < 75; i++) {
    const incident = await (
      await p.request.get(origin + "/incidents/" + id)
    ).json();
    if (incident.status === "reviewed") {
      assert.equal(incident.result.review.verdict, "release_config");
      break;
    }
    assert(i < 74 && incident.status !== "failed");
    await p.waitForTimeout(1000);
  }
  console.log(
    "Application, staging service, resume and reviewed investigation passed",
  );
  await p.locator('nav a[href="#settings"]').click();
  const form = p.getByRole("region", { name: "Product feedback" });
  await form.getByLabel("Rating").selectOption("4");
  const message = "Add more examples for staging services.";
  await form.getByLabel("What could we improve?").fill(message);
  await form.getByText("Send feedback").click();
  await form.getByText(message).waitFor();
  const endpoint = origin + "/product-feedback";
  const notes = await (await p.request.get(endpoint)).json();
  assert.equal(notes.length, 1);
  assert.equal(notes[0].rating, 4);
  assert.equal(
    (
      await p.request.post(endpoint, {
        headers: { Origin: origin },
        data: { category: "setup", rating: 4, message: "password=example" },
      })
    ).status(),
    422,
  );
  assert.deepEqual(await (await other.request.get(endpoint)).json(), []);
  assert.equal(
    (
      await other.request.post(endpoint + "/" + notes[0].id + "/review", {
        headers: { Origin: origin },
        data: {},
      })
    ).status(),
    404,
  );
  await form.getByText("Mark reviewed").click();
  await form.getByText("Reviewed", { exact: true }).waitFor();
  await p.reload();
  await form.getByText("Reviewed", { exact: true }).waitFor();
  await form.screenshot({ path: ".tools/feedback34.png" });
  console.log("Feedback submitted, isolated, reviewed and persisted");
}
