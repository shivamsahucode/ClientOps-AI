import { useState } from "react";
import { api, route, useData } from "./lib";

type App = { id: string; name: string; services: { name: string }[] };
export function Setup() {
  const [version, bump] = useState(0),
    [selected, select] = useState(""),
    [error, fail] = useState(""),
    [busy, set] = useState(false);
  const catalog = useData<App[]>("/applications", version);
  const app = catalog.data?.find((a) => a.id === selected);
  const ready = app && app.services.length > 0;
  if (catalog.error) return <p role="alert">{catalog.error}</p>;
  if (!catalog.data) return <p>Loading applications…</p>;
  return (
    <section className="panel launch34" aria-label="Company setup">
      <small>COMPANY SETUP · STEP {ready ? 3 : app ? 2 : 1} OF 3</small>
      <h2>
        {ready
          ? "Try an investigation"
          : app
            ? "Add a staging service"
            : "Register your first application"}
      </h2>
      <progress max="3" value={ready ? 3 : app ? 2 : 1} />
      <form
        key={selected}
        onSubmit={async (e) => {
          e.preventDefault();
          const name = new FormData(e.currentTarget).get("name");
          set(true);
          fail("");
          try {
            if (!app) {
              const r = await api<{ id: string }>("/applications", { name });
              select(r.id);
              bump((v) => v + 1);
            } else if (!ready) {
              await api("/applications/" + app.id + "/services", {
                name,
                environment: "staging",
              });
              bump((v) => v + 1);
            } else {
              const r = await api<{ id: string }>("/incidents", {
                scenario: "release",
                ticket: "Sample release investigation",
              });
              location.hash = route(r.id);
            }
          } catch (err) {
            fail((err as Error).message);
          } finally {
            set(false);
          }
        }}
      >
        {app ? (
          <p>
            Application · <strong>{app.name}</strong>
          </p>
        ) : (
          catalog.data.length > 0 && (
            <label>
              Resume setup
              <select value="" onChange={(e) => select(e.target.value)}>
                <option value="">Choose an existing application</option>
                {catalog.data.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
            </label>
          )
        )}
        {ready ? (
          <p>
            Your catalog includes {app.services[0].name}. The optional sample
            uses simulated release evidence. Open the case and select Start
            investigation.
          </p>
        ) : (
          <label>
            {app ? "Staging service name" : "Application name"}
            <input
              name="name"
              required
              maxLength={app ? 80 : 60}
              pattern={app ? "[A-Za-z0-9][A-Za-z0-9_.\\-]*" : undefined}
              placeholder={app ? "payments-api" : "Storefront"}
            />
          </label>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="row">
          <button className="primary" disabled={busy}>
            {ready
              ? "Create sample incident"
              : app
                ? "Save service"
                : "Save application"}
          </button>
          {app && (
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                select("");
                fail("");
              }}
            >
              Choose application
            </button>
          )}
          <a href="#applications">Manage applications</a>
        </div>
      </form>
      <p>
        Next, connect telemetry in Applications and invite teammates in{" "}
        <a href="#settings">Settings</a>.{" "}
        <a href="/launch#guide">Read the guide</a>
      </p>
    </section>
  );
}

type Note = {
  id: string;
  category: string;
  rating: number;
  message: string;
  created_at: string;
  reviewed_at: string | null;
};
export function Feedback({ admin }: { admin: boolean }) {
  const [v, bump] = useState(0),
    [offset, move] = useState(0),
    [busy, set] = useState(false),
    [error, fail] = useState(""),
    [sent, confirm] = useState(false);
  const inbox = useData<Note[]>(
    admin ? "/product-feedback?offset=" + offset : "",
    v,
  );
  async function send(form?: HTMLFormElement, id?: string) {
    set(true);
    fail("");
    confirm(false);
    try {
      if (form) {
        const data = new FormData(form);
        await api("/product-feedback", {
          category: data.get("category"),
          rating: Number(data.get("rating")),
          message: data.get("message"),
        });
        form.reset();
        confirm(true);
        move(0);
      } else await api("/product-feedback/" + id + "/review", {});
      bump((n) => n + 1);
    } catch (err) {
      fail((err as Error).message);
    } finally {
      set(false);
    }
  }
  return (
    <section className="panel launch34" aria-label="Product feedback">
      <h2>Product feedback</h2>
      <p>
        Shared with this workspace’s administrators. Leave out credentials and
        customer details. <a href="/launch#privacy">Data handling</a>
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void send(e.currentTarget);
        }}
      >
        <label>
          Topic
          <select name="category">
            <option value="setup">Setup</option>
            <option value="investigation">Investigations</option>
            <option value="other">Other</option>
          </select>
        </label>
        <label>
          Rating
          <select name="rating" required defaultValue="">
            <option value="">Choose a rating</option>
            {[1, 2, 3, 4, 5].map((n) => (
              <option key={n} value={n}>
                {n} / 5
              </option>
            ))}
          </select>
        </label>
        <label>
          What could we improve?
          <textarea name="message" required maxLength={1000} />
        </label>
        <button className="primary" disabled={busy}>
          Send feedback
        </button>
        {sent && <p role="status">Feedback saved in this workspace.</p>}
      </form>
      {(error || inbox.error) && <p role="alert">{error || inbox.error}</p>}
      {admin && (
        <>
          <h3>Feedback inbox</h3>
          {inbox.data?.length === 0 && <p>No feedback yet.</p>}
          {inbox.data?.slice(0, 20).map((n) => (
            <div className="entry" key={n.id}>
              <strong>
                {n.category} · {n.rating}/5
              </strong>{" "}
              · {new Date(n.created_at).toLocaleDateString()}
              <p>{n.message}</p>
              {n.reviewed_at ? (
                <span>Reviewed</span>
              ) : (
                <button disabled={busy} onClick={() => send(undefined, n.id)}>
                  Mark reviewed
                </button>
              )}
            </div>
          ))}
          {offset > 0 && (
            <button onClick={() => move(offset - 20)}>Previous feedback</button>
          )}
          {inbox.data && inbox.data.length > 20 && (
            <button onClick={() => move(offset + 20)}>More feedback</button>
          )}
        </>
      )}
    </section>
  );
}
