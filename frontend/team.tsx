import { useState } from "react";
import { api, State, useData, useSession } from "./lib";
type Details = { name: string; workspace: string };
type Member = {
  id: string;
  email: string | null;
  role: string;
  owner: boolean;
  self: boolean;
};
export function OrganizationForm({
  initial,
  refresh,
}: {
  initial?: Details;
  refresh?: () => void;
}) {
  const [message, say] = useState(""),
    [busy, set] = useState(false);
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        const data = Object.fromEntries(new FormData(e.currentTarget));
        set(true);
        say("");
        try {
          await api(initial ? "/workspace" : "/organizations", data);
          if (!initial) {
            location.reload();
            return;
          }
          say("Workspace saved.");
          refresh?.();
        } catch (e) {
          say((e as Error).message);
        } finally {
          set(false);
        }
      }}
    >
      <h2>{initial ? "Workspace settings" : "Create your organization"}</h2>
      {!initial && (
        <p>
          You’ll own a private workspace for simulations and live lab
          investigations. Each account can join one team. Use your invitation
          instead if you already have one.
        </p>
      )}
      <label>
        Organization name
        <input
          name="name"
          defaultValue={initial?.name}
          required
          maxLength={60}
          placeholder="Acme"
        />
      </label>
      <label>
        Workspace name
        <input
          name="workspace"
          defaultValue={initial?.workspace}
          required
          maxLength={60}
          placeholder="Incident response"
        />
      </label>
      <button disabled={busy} className="primary">
        {initial ? "Save changes" : "Create organization"}
      </button>
      <p role="status">{message}</p>
    </form>
  );
}
export function Team({ version }: { version: number }) {
  const { snapshot, refresh } = useSession();
  const { data, error } = useData<Member[]>("/team/members", version);
  const [busy, set] = useState(false),
    [message, say] = useState("");
  const custom = snapshot.tenant.startsWith("org_");
  const roles = [
    "support",
    "investigator",
    "auditor",
    ...(custom ? ["reviewer", "approver", "admin"] : []),
    "disabled",
  ];
  async function change(m: Member, role: string) {
    if (
      !confirm(
        "Change " +
          (m.email || m.id) +
          " from " +
          m.role +
          " to " +
          role +
          "? This affects their next request.",
      )
    )
      return;
    set(true);
    try {
      await api("/team/members/" + m.id, { role });
      say("Role updated.");
      refresh();
    } catch (e) {
      say((e as Error).message);
    } finally {
      set(false);
    }
  }
  return (
    <>
      <section className="panel">
        <OrganizationForm initial={snapshot.organization} refresh={refresh} />
      </section>
      <section className="panel">
        <div className="row">
          <h2>Workspace members</h2>
          <button onClick={refresh}>Refresh members</button>
        </div>
        <p>
          Support creates tickets. Investigators run diagnostics. Auditors read
          audit logs.{" "}
          {custom
            ? "Reviewers inspect and escalate patches. Approvers can authorize GitHub drafts. Admins manage the workspace and team."
            : "Seeded accounts are managed separately in Keycloak."}{" "}
          Disabled members lose access until reactivated.
        </p>
        {!data ? (
          <State error={error} />
        ) : !data.length ? (
          <p>No accepted invitations yet.</p>
        ) : (
          data.map((m) => (
            <div key={m.id} className="row entry">
              <strong style={{ textTransform: "none" }}>
                {m.email || "Member " + m.id.slice(0, 8)}{" "}
                {m.self ? "(you)" : ""}
              </strong>
              {m.owner ? (
                "Owner"
              ) : m.self ? (
                m.role
              ) : (
                <select
                  aria-label={"Role for " + (m.email || m.id)}
                  disabled={busy}
                  value={m.role}
                  onChange={(e) => change(m, e.target.value)}
                >
                  {roles.map((r) => (
                    <option key={r}>{r}</option>
                  ))}
                </select>
              )}
            </div>
          ))
        )}
        <p role="status">{message}</p>
      </section>
    </>
  );
}
