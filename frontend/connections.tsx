import { useState } from "react";
import { api, State, useData, useSession, stamp, Badge } from "./lib";

type Connection = {
  provider: string;
  mode: string;
  health?: string;
  checked_at?: string;
  endpoints: string[];
  endpoint?: string;
  repository?: string;
  environment?: string;
  publisher: boolean;
};

const names: Record<string, string> = {
  github: "GitHub",
  prometheus: "Prometheus",
  loki: "Loki",
  tempo: "Tempo",
};

function ConnectionCard({ item }: { item: Connection }) {
  const { refresh } = useSession();
  const [editing, edit] = useState(false),
    [busy, lock] = useState(false),
    [message, say] = useState("");
  const [endpoint, choose] = useState(item.endpoint || "lab");
  const github = item.provider === "github",
    disabled = item.mode === "disconnected";
  const name = names[item.provider];
  async function act(
    operation: string,
    body: Record<string, FormDataEntryValue> = {},
  ) {
    if (busy) return;
    if (
      operation === "disconnect" &&
      !confirm(
        "Disconnect " +
          name +
          " and remove saved credentials from this workspace? The provider token itself must be revoked separately.",
      )
    )
      return;
    lock(true);
    say("");
    try {
      const result = await api<{ status: string }>(
        "/integrations/" + item.provider + "/" + operation,
        body,
      );
      say(
        result.status === "saved"
          ? "Saved. Test the connection to verify access."
          : result.status === "failed"
            ? "Check failed. Verify the destination, permissions and credentials."
            : result.status === "healthy"
              ? "Connection verified."
              : result.status,
      );
      edit(false);
      refresh();
    } catch (e) {
      say((e as Error).message);
    } finally {
      lock(false);
    }
  }
  return (
    <section className="panel connection" aria-label={name}>
      <div className="row">
        <h2>{name}</h2>
        <Badge value={disabled ? "disconnected" : item.health || "untested"} />
      </div>
      <p>
        {disabled
          ? "Disabled for new investigations."
          : github
            ? item.repository
              ? item.repository +
                " · " +
                item.environment +
                " · " +
                (item.publisher ? "Publisher configured" : "Read only")
              : "Server defaults · optional GitHub history"
            : item.endpoint && item.endpoint !== "lab"
              ? item.endpoint
              : "Local checkout lab"}
      </p>
      {item.checked_at && <small>Last check · {stamp(item.checked_at)}</small>}
      {editing ? (
        <form
          autoComplete="off"
          onSubmit={(e) => {
            e.preventDefault();
            const data = Object.fromEntries(new FormData(e.currentTarget));
            if (!data.publisher) delete data.publisher;
            void act("save", data);
          }}
        >
          {github ? (
            <>
              <label>
                Repository
                <input
                  name="repository"
                  required
                  defaultValue={item.repository}
                  placeholder="owner/repository"
                />
              </label>
              <label>
                Deployment environment
                <input
                  name="environment"
                  defaultValue={item.environment || "production"}
                  required
                />
              </label>
              <label>
                Read token
                <input
                  type="password"
                  name="token"
                  autoComplete="new-password"
                  required
                />
              </label>
              <label>
                Publisher token (optional)
                <input
                  type="password"
                  name="publisher"
                  autoComplete="new-password"
                />
              </label>
              <p>
                Saving replaces both credentials. Leave the publisher blank to
                disable draft creation. Testing checks read access only.
              </p>
            </>
          ) : (
            <>
              <label>
                Data source
                <select
                  name="endpoint"
                  value={endpoint}
                  onChange={(e) => choose(e.target.value)}
                >
                  <option value="lab">Local checkout lab</option>
                  {item.endpoints.map((url) => (
                    <option key={url} value={url}>
                      {url}
                    </option>
                  ))}
                </select>
              </label>
              {endpoint !== "lab" && (
                <label>
                  Bearer token
                  <input
                    name="token"
                    type="password"
                    autoComplete="new-password"
                    required
                  />
                </label>
              )}
              <p>
                External endpoints require server approval. Saving replaces the
                previous connection.
              </p>
            </>
          )}
          <div className="tools">
            <button className="primary" disabled={busy}>
              Save connection
            </button>
            <button type="button" disabled={busy} onClick={() => edit(false)}>
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <div className="tools">
          <button
            disabled={busy}
            onClick={() => {
              choose(
                item.endpoints.includes(item.endpoint || "")
                  ? item.endpoint!
                  : "lab",
              );
              edit(true);
              say("");
            }}
          >
            {disabled ? "Reconnect" : "Configure"}
          </button>
          {!disabled && (
            <>
              <button disabled={busy} onClick={() => act("test")}>
                Test connection
              </button>
              <button disabled={busy} onClick={() => act("disconnect")}>
                Disconnect
              </button>
            </>
          )}
        </div>
      )}
      <div role="status">{busy ? "Working…" : message}</div>
    </section>
  );
}

export default function Connections({ version }: { version: number }) {
  const { data, error } = useData<Connection[]>("/integrations", version);
  if (!data) return <State error={error} />;
  return (
    <div className="connections">
      {data.map((item) => (
        <ConnectionCard key={item.provider} item={item} />
      ))}
    </div>
  );
}
