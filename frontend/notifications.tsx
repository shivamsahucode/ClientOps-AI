import { Bell } from "lucide-react";
import { useRef, useState } from "react";
import { api, useData, stamp } from "./lib";
type Notice = {
  id: number;
  case: string;
  title: string;
  unread: boolean;
  team?: string;
  at: string;
  draft: string;
  link: string;
};
export default function Notifications({ version }: { version: number }) {
  const modal = useRef<HTMLDialogElement>(null);
  const [pages, set] = useState<number[]>([]),
    [revision, bump] = useState(0),
    [error, say] = useState("");
  const { data, error: failure } = useData<{ items: Notice[]; unread: number }>(
    pages.length
      ? "/notifications?before=" + pages[pages.length - 1]
      : "/notifications",
    version + revision,
    15000,
  );
  const unread = data?.items.filter((n) => n.unread).map((n) => n.id) || [];
  async function mark(ids: number[]) {
    try {
      await api("/notifications/read", { ids });
      say("");
      bump((x) => x + 1);
    } catch (e) {
      say((e as Error).message);
    }
  }
  return (
    <>
      <button
        aria-label="Notifications"
        className="noticeBell"
        onClick={() => modal.current?.showModal()}
      >
        <Bell size={17} />
        <strong aria-live="polite">
          {data?.unread ?? (failure ? "!" : "…")}
        </strong>
      </button>
      <dialog
        ref={modal}
        className="noticeFeed"
        aria-label="Notifications"
        onClose={() => set([])}
      >
        <div className="row">
          <h2>Notifications</h2>
          <button onClick={() => modal.current?.close()}>Close</button>
        </div>
        <div className="row">
          <strong>{data?.unread ?? 0} unread</strong>
          <button disabled={!unread.length} onClick={() => mark(unread)}>
            Mark page read
          </button>
        </div>
        {(error || failure) && <p role="alert">{error || failure}</p>}
        {data && !data.items.length && <p>No more updates.</p>}
        {data?.items.map((n) => (
          <section key={n.id} className="noticeItem" data-unread={n.unread}>
            <div className="row">
              <a
                href={n.link}
                onClick={() => {
                  if (n.unread) mark([n.id]);
                  modal.current?.close();
                }}
              >
                {n.title}
                {n.team ? " · " + n.team : ""}
              </a>
              {n.unread && (
                <button onClick={() => mark([n.id])}>Mark read</button>
              )}
            </div>
            <p>
              {stamp(n.at)} · {n.case.slice(0, 8)}
            </p>
            <details>
              <summary>Customer response draft</summary>
              <p>Review before sharing. No message has been sent.</p>
              <textarea
                aria-label="Customer response draft"
                key={n.draft}
                defaultValue={n.draft}
                rows={4}
              />
            </details>
          </section>
        ))}
        <div className="row">
          <button
            disabled={!pages.length}
            onClick={() => set(pages.slice(0, -1))}
          >
            Newer
          </button>
          <button
            disabled={data?.items.length !== 25}
            onClick={() => data && set([...pages, data.items[24].id])}
          >
            Older
          </button>
        </div>
      </dialog>
    </>
  );
}
