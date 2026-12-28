import Fixes from "./fixes";
import CodeSearch from "./code-search";
import { Sources } from "./alerts";
import Telemetry from "./telemetry";
import { useState } from "react";
import { Boxes, Plus, Activity, ArrowRight } from "lucide-react";
import { api, Badge, State, stamp, useData, useSession } from "./lib";

type Service = {
  id: string;
  name: string;
  environment: string;
  repositories: string[];
  monitoring: string[];
  dependencies: string[];
  health: string;
  checked_at?: string;
};
type Application = { id: string; name: string; services: Service[] };
const environments = ["production", "staging", "development"];

export default function Applications({ version }: { version: number }) {
  const { allowed, refresh, poll } = useSession();
  const admin = allowed("admin");
  const { data, error } = useData<Application[]>(
    "/applications",
    version,
    poll ? 30000 : 0,
  );
  const [selected, select] = useState(""),
    [env, choose] = useState("production");
  const [form, edit] = useState(""),
    [busy, lock] = useState(false),
    [message, say] = useState("");
  if (!data) return <State error={error} />;
  const app = data.find((a) => a.id === selected) || data[0];
  const services = app?.services.filter((s) => s.environment === env) || [];
  const current = services.find((s) => s.id === form);
  const path = "/applications/" + app?.id;
  function open(value = "") {
    edit(value);
    say("");
  }
  async function send(url: string, body: unknown, success: string) {
    if (busy) return;
    lock(true);
    say("");
    try {
      const result = await api<{ id?: string; available?: boolean }>(url, body);
      if (url === "/applications") select(result.id || "");
      refresh();
      edit("");
      say(
        result.available === false
          ? "Prometheus unavailable. Check Integrations."
          : success,
      );
    } catch (e) {
      say((e as Error).message);
    } finally {
      lock(false);
    }
  }
  const up = services.filter((s) => s.health === "up").length,
    down = services.filter((s) => s.health === "down").length;
  const status = down
    ? "down"
    : services.length && up === services.length
      ? "up"
      : "unknown";
  return (
    <div className="catalog">
      <section className="panel">
        <div className="row">
          <div>
            <small>Service catalog</small>
            <h2>
              {data.length} {data.length === 1 ? "application" : "applications"}{" "}
              · {data.reduce((n, a) => n + a.services.length, 0)} deployments
            </h2>
          </div>
          {admin && (
            <button
              className="primary"
              disabled={busy}
              onClick={() => open("application")}
            >
              <Plus />
              Register application
            </button>
          )}
        </div>
        {data.length > 0 && (
          <div className="tools">
            <select
              aria-label="Application"
              value={app.id}
              disabled={busy}
              onChange={(e) => {
                select(e.target.value);
                open();
              }}
            >
              {data.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
            <select
              aria-label="Environment"
              disabled={busy}
              value={env}
              onChange={(e) => {
                choose(e.target.value);
                open();
              }}
            >
              {environments.map((e) => (
                <option key={e} value={e}>
                  {e} ({app.services.filter((s) => s.environment === e).length})
                </option>
              ))}
            </select>
            {admin && (
              <>
                <button disabled={busy} onClick={() => open("rename")}>
                  Rename
                </button>
                {!app.services.length && (
                  <button
                    disabled={busy}
                    onClick={() =>
                      confirm(
                        "Remove empty application " +
                          app.name +
                          " and revoke its telemetry keys?",
                      ) && send(path + "/remove", {}, "Application removed.")
                    }
                  >
                    Remove application
                  </button>
                )}
              </>
            )}
          </div>
        )}
        {admin && (form === "application" || form === "rename") && (
          <form
            key={form}
            onSubmit={(e) => {
              e.preventDefault();
              void send(
                "/applications",
                {
                  name: new FormData(e.currentTarget).get("name"),
                  id: form === "rename" ? app.id : undefined,
                },
                "Application saved.",
              );
            }}
          >
            <label>
              Application name
              <input
                name="name"
                required
                maxLength={60}
                defaultValue={form === "rename" ? app.name : ""}
              />
            </label>
            <div className="tools">
              <button disabled={busy} className="primary">
                Save application
              </button>
              <button type="button" onClick={() => open()}>
                Cancel
              </button>
            </div>
          </form>
        )}
        {message && <p role="status">{message}</p>}
      </section>
      {!app ? (
        <State empty="No applications registered yet." />
      ) : (
        <>
          <section className="panel">
            <div className="row">
              <h2>
                <Boxes /> {app.name} · {env}
              </h2>
              <Badge value={status} />
            </div>
            <code>Application ID · {app.id}</code>
            <p>
              {up} up · {down} down · {services.length - up - down} without a
              current reading
            </p>
            <p>
              Health reflects Prometheus scrape results for this environment.
              Missing readings and checks older than five minutes count as
              unknown.
            </p>
            {admin && (
              <div className="tools">
                <button
                  className="primary"
                  disabled={busy}
                  onClick={() => open("service")}
                >
                  <Plus />
                  Add service
                </button>
                {services.some((s) => s.monitoring.includes("prometheus")) && (
                  <button
                    disabled={busy}
                    onClick={() =>
                      send(
                        path + "/health/" + env,
                        {},
                        "Health check complete.",
                      )
                    }
                  >
                    <Activity />
                    Check health
                  </button>
                )}
                <a href="#integrations">Integrations</a>
              </div>
            )}
            {admin && (form === "service" || current) && (
              <form
                key={form}
                onSubmit={(e) => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  void send(
                    path + "/services",
                    {
                      id: current?.id,
                      name: f.get("name"),
                      environment: env,
                      repositories: String(f.get("repositories"))
                        .split(/[,\s]+/)
                        .filter(Boolean),
                      monitoring: f.getAll("monitoring"),
                      dependencies: f.getAll("dependencies"),
                    },
                    "Service saved.",
                  );
                }}
              >
                <h3>
                  {current ? "Edit" : "Register"} service · {env}
                </h3>
                <label>
                  Service name
                  <input
                    required
                    name="name"
                    maxLength={80}
                    pattern={"[A-Za-z0-9][A-Za-z0-9_.\\-]*"}
                    defaultValue={current?.name}
                    placeholder="payment-api"
                  />
                </label>
                <label>
                  GitHub repositories
                  <textarea
                    name="repositories"
                    defaultValue={current?.repositories.join("\n")}
                    placeholder="owner/repository, owner/second-repository"
                  />
                </label>
                <p>
                  Repository links document ownership. They do not grant access
                  or change the approved publishing target.
                </p>
                <fieldset>
                  <legend>Monitoring sources</legend>
                  {["prometheus", "loki", "tempo"].map((p) => (
                    <label key={p}>
                      <input
                        type="checkbox"
                        name="monitoring"
                        value={p}
                        defaultChecked={
                          current ? current.monitoring.includes(p) : true
                        }
                      />{" "}
                      {p}
                    </label>
                  ))}
                </fieldset>
                {services.some((s) => s !== current) && (
                  <fieldset>
                    <legend>Depends on</legend>
                    {services
                      .filter((s) => s !== current)
                      .map((s) => (
                        <label key={s.id}>
                          <input
                            type="checkbox"
                            name="dependencies"
                            value={s.id}
                            defaultChecked={current?.dependencies.includes(
                              s.id,
                            )}
                          />{" "}
                          {s.name}
                        </label>
                      ))}
                  </fieldset>
                )}
                <div className="tools">
                  <button className="primary" disabled={busy}>
                    Save service
                  </button>
                  <button type="button" onClick={() => open()}>
                    Cancel
                  </button>
                </div>
              </form>
            )}
          </section>
          <Sources key={"sources" + app.id + env} id={app.id} env={env} />
          <Telemetry
            key={app.id + env}
            path={path + "/telemetry/" + env}
            version={version}
          />
          {!services.length && !form && (
            <State empty={"No services registered in " + env + "."} />
          )}
          <div className="connections">
            {services.map((s) => (
              <section className="panel connection" key={s.id}>
                <div className="row">
                  <h2>{s.name}</h2>
                  <Badge value={s.health} />
                </div>
                <p>
                  {s.checked_at
                    ? "Checked " + stamp(s.checked_at)
                    : "No health check yet"}{" "}
                  · {s.monitoring.join(", ") || "No monitoring"}
                </p>
                {s.repositories.map((r) => (
                  <div key={r}>
                    <a
                      href={"https://github.com/" + r}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {r} ↗
                    </a>
                    {allowed("admin", "investigator") && (
                      <CodeSearch
                        path={path + "/services/" + s.id + "/code"}
                        repo={r}
                        admin={admin}
                      />
                    )}
                    {allowed("admin", "approver", "reviewer") && (
                      <Fixes
                        path={path + "/services/" + s.id + "/code/fixes"}
                        repo={r}
                      />
                    )}
                  </div>
                ))}
                <h3>Dependencies</h3>
                {s.dependencies.length ? (
                  s.dependencies.map((id) => {
                    const target = services.find((t) => t.id === id);
                    return (
                      target && (
                        <p key={id}>
                          <ArrowRight /> {target.name}{" "}
                          <Badge value={target.health} />
                        </p>
                      )
                    );
                  })
                ) : (
                  <p>None recorded</p>
                )}
                {admin && (
                  <div className="tools">
                    <button disabled={busy} onClick={() => open(s.id)}>
                      Edit service
                    </button>
                    <button
                      disabled={busy}
                      onClick={() =>
                        confirm(
                          "Remove " +
                            s.name +
                            " and its telemetry from " +
                            env +
                            "? Active exporters can register it again.",
                        ) &&
                        send(
                          path + "/services/" + s.id + "/remove",
                          {},
                          "Service removed.",
                        )
                      }
                    >
                      Remove service
                    </button>
                  </div>
                )}
              </section>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
