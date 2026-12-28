import { randomBytes } from "node:crypto";
import assert from "node:assert/strict";

const attr = (key, value) => ({
  key,
  value:
    typeof value === "number" ? { intValue: value } : { stringValue: value },
});
export async function pilots(page, origin, observations) {
  const post = async (path, data = {}) => {
    const r = await page.request.post(origin + path, {
      headers: { Origin: origin },
      data,
    });
    assert(r.ok(), path + " " + r.status());
    return r.json();
  };
  const booking = observations.find((o) => o.name === "booking");
  if (booking) observations.push({ ...booking, name: "unclassified" });
  for (const o of observations) {
    const blind = o.name === "unclassified";
    const commerce = o.name === "commerce-payment";
    assert(
      [
        "tasks",
        "booking",
        "inventory",
        "commerce-payment",
        "unclassified",
      ].includes(o.name),
    );
    const { id } = await post("/applications", { name: "Pilot " + o.name });
    const prefix = "/applications/" + id + "/telemetry/staging/";
    const { token } = await post(prefix + "rotate");
    const traceId = commerce ? o.trace : randomBytes(16).toString("hex");
    try {
      if (commerce) {
        const response = await page.request.post(origin + "/v1/traces", {
          headers: {
            Authorization: "Bearer " + token,
            Origin: origin,
            "Content-Type": "application/x-protobuf",
          },
          data: Buffer.from(o.protobuf, "base64"),
        });
        assert.equal(response.status(), 200);
      } else {
        const span = {
          traceId,
          spanId: randomBytes(8).toString("hex"),
          name: "HTTP " + o.method,
          startTimeUnixNano: o.start,
          endTimeUnixNano: o.end,
          status: { code: 2 },
          attributes: [
            attr("http.request.method", o.method),
            attr("http.response.status_code", o.status),
            attr("contract.kind", o.kind),
            attr("contract.actual", o.actual),
            attr("contract.expected", o.expected),
          ],
        };
        if (blind) {
          span.attributes = span.attributes.slice(0, 2);
          delete span.status;
        }
        const response = await page.request.post(origin + "/v1/traces", {
          headers: { Authorization: "Bearer " + token, Origin: origin },
          data: {
            resourceSpans: [
              {
                resource: { attributes: [attr("service.name", o.name)] },
                scopeSpans: [{ spans: [span] }],
              },
            ],
          },
        });
        assert.equal(response.status(), 200);
      }
    } finally {
      await post(prefix + "revoke");
    }
    const inbox = await (await page.request.get(origin + "/alerts")).json();
    const alert = inbox.find(
      (a) => a.trace_id === traceId && a.service === o.name,
    );
    assert.equal(alert?.service, o.name);
    const report = await (
      await page.request.get(origin + "/incidents/" + alert.case_id + "/alert")
    ).json();
    const diagnosis = report.investigation;
    assert.equal(diagnosis.candidate, o.name);
    if (blind) {
      assert.equal(diagnosis.root_cause?.probable, null);
      await page.goto(origin + "/#case/" + alert.case_id);
      const region = page.getByRole("region", { name: "Root cause analysis" });
      await region
        .getByText("Insufficient evidence", { exact: false })
        .waitFor();
      await region.screenshot({ path: ".tools/pilot-unclassified.png" });
      console.log(
        "Verified unclassified HTTP error without unsupported attribution",
      );
      continue;
    }
    assert(
      diagnosis.root_cause?.probable?.includes(
        commerce
          ? "Reduced connection pool capacity after deployment"
          : "declared contract",
      ),
    );
    await page.goto(origin + "/#case/" + alert.case_id);
    const panel = page.getByRole("region", { name: "Root cause analysis" });
    await panel
      .getByText(
        commerce
          ? "Payment API returned HTTP 500"
          : "observed " + o.actual + ", expected " + o.expected,
        {
          exact: false,
        },
      )
      .waitFor();
    assert((await panel.innerText()).includes(diagnosis.root_cause.probable));
    await panel.screenshot({ path: ".tools/pilot-" + o.name + ".png" });
    console.log("Verified", o.name, diagnosis.root_cause.probable);
  }
}
