import { saveDownload } from "./downloads";
import { useRef, useState, useEffect } from "react";
import { FileSpreadsheet } from "lucide-react";
import { request } from "./api";

export const priorities = ["Urgent", "High", "Normal", "Low"];
export const states = ["Open", "In review", "Waiting for vendor", "Resolved"];
type Workload = {
  outstanding: number;
  overdue: number;
  waiting: number;
  highUrgent: number;
  closures: number;
  meanHours: string | null;
  medianHours: string | null;
};
type Monthly = Workload & {
  through: string;
  month: string;
  opening: number;
  saved: number;
  reopened: number;
  priorities: Record<string, number>;
  reviewers: (Workload & { reviewer: string })[];
};

export function Management({ today }: { today: string }) {
  const [month, setMonth] = useState(today.slice(0, 7));
  const [report, show] = useState<Monthly>();
  const [error, fail] = useState("");
  const [busy, working] = useState(false);
  async function run(excel = false) {
    fail("");
    working(true);
    try {
      const response = await request(
        "/reconcile/management?month=" +
          encodeURIComponent(month) +
          (excel ? "&excel=true" : ""),
      );
      if (!excel) show(await response.json());
      else {
        await saveDownload(
          "SumRivet-management-" + month + ".xlsx",
          await response.blob(),
        );
      }
    } catch (e) {
      fail((e as Error).message);
    } finally {
      working(false);
    }
  }
  return (
    <section
      className="gst-view management-view"
      aria-label="Monthly management"
    >
      <div className="gst-bar">
        <h3>Monthly management</h3>
        <div className="gst-actions">
          <input
            aria-label="Management month"
            type="month"
            value={month}
            max={today.slice(0, 7)}
            disabled={busy}
            onChange={(e) => {
              setMonth(e.target.value);
              show(undefined);
              fail("");
            }}
          />
          <button disabled={busy || !month} onClick={() => void run()}>
            {report ? "Refresh report" : "View report"}
          </button>
        </div>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {busy && <p role="status">Preparing report…</p>}
      {report ? (
        <>
          <p>
            Workspace activity through {report.through} · Local calendar month ·
            Each saved comparison counts separately.
          </p>
          <div className="case-totals">
            <span>
              <b>{report.opening}</b>Opening backlog
            </span>
            <span>
              <b>{report.saved}</b>New cases
            </span>
            <span>
              <b>{report.reopened}</b>Reopened
            </span>
            <span>
              <b>{report.closures}</b>Closures
            </span>
            <span>
              <b>{report.outstanding}</b>Closing backlog
            </span>
          </div>
          <div className="gst-bar">
            <h3>Reviewer workload</h3>
            <p>
              Mean {report.meanHours ?? "—"} h · Median{" "}
              {report.medianHours ?? "—"} h
            </p>
          </div>
          {report.reviewers.length ? (
            <div
              className="management-table"
              tabIndex={0}
              role="region"
              aria-label="Reviewer workload"
            >
              <table className="gst-trend">
                <thead>
                  <tr>
                    {[
                      "Reviewer",
                      "Outstanding",
                      "Overdue",
                      "Waiting",
                      "High / urgent",
                      "Closures",
                      "Mean h",
                      "Median h",
                    ].map((h) => (
                      <th key={h} scope="col">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {report.reviewers.map((r) => (
                    <tr key={r.reviewer}>
                      <th scope="row">{r.reviewer || <em>Unassigned</em>}</th>
                      <td>{r.outstanding}</td>
                      <td>{r.overdue}</td>
                      <td>{r.waiting}</td>
                      <td>{r.highUrgent}</td>
                      <td>{r.closures}</td>
                      <td>{r.meanHours ?? "—"}</td>
                      <td>{r.medianHours ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p>No outstanding cases or closures for this month.</p>
          )}
          <div className="gst-actions">
            <strong>Outstanding by priority</strong>
            {priorities.map((p) => (
              <span key={p}>
                {p} · {report.priorities[p] ?? 0}
              </span>
            ))}
          </div>
          <p>
            Workload uses the reviewer assigned at cutoff. Closures count for
            the reviewer assigned at resolution. Hours include waiting time
            since save or reopening and round to two decimals. A dash means no
            closures.
          </p>
          <div className="gst-bar">
            <p>The Excel report includes reviewer labels. Keep it internal.</p>
            <button
              className="primary"
              disabled={busy}
              onClick={() => void run(true)}
            >
              <FileSpreadsheet size={16} />
              Download monthly Excel
            </button>
          </div>
        </>
      ) : (
        <p>
          Review workload and resolution times across all saved comparisons for
          a calendar month.
        </p>
      )}
    </section>
  );
}

export function BulkEditor({
  positions,
  close,
  save,
}: {
  positions: number[];
  close: () => void;
  save: (patch: Record<string, string>) => Promise<void>;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [busy, working] = useState(false);
  const [error, fail] = useState("");
  const [owner, setOwner] = useState("");
  const [date, setDate] = useState("");
  const [status, setStatus] = useState("");
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  async function submit(data: FormData) {
    const value = (k: string) => String(data.get(k) ?? "").trim();
    const patch: Record<string, string> = { note: value("note") };
    if (owner) patch.reviewer = owner === "assign" ? value("reviewer") : "";
    if (status) patch.status = status;
    if (value("priority")) patch.priority = value("priority");
    if (date && status !== "Resolved")
      patch.due = date === "set" ? value("due") : "";
    if (!patch.note || (owner === "assign" && !patch.reviewer)) {
      fail("Enter a note and check the reviewer name.");
      return;
    }
    if (Object.keys(patch).length === 1) {
      fail("Choose at least one change.");
      return;
    }
    working(true);
    fail("");
    try {
      ref.current?.close();
      await save(patch);
    } catch (e) {
      ref.current?.showModal();
      fail((e as Error).message);
      working(false);
    }
  }
  return (
    <dialog
      className="case-editor"
      aria-labelledby="bulk-title"
      ref={ref}
      onCancel={(e) => {
        if (busy) e.preventDefault();
        else close();
      }}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submit(new FormData(e.currentTarget));
        }}
      >
        <fieldset className="case-content" disabled={busy}>
          <div className="gst-bar">
            <h2 id="bulk-title">Update {positions.length} selected</h2>
            <button type="button" onClick={close}>
              Cancel
            </button>
          </div>
          <details className="gst-help">
            <summary>Selected case numbers</summary>
            <p>{positions.map((i) => i + 1).join(", ")}</p>
          </details>
          <div className="gst-picker">
            <label>
              Assignment
              <select value={owner} onChange={(e) => setOwner(e.target.value)}>
                <option value="">Keep reviewers</option>
                <option value="assign">Assign reviewer</option>
                <option value="clear">Unassign</option>
              </select>
            </label>
            {owner === "assign" && (
              <label>
                New reviewer
                <input
                  required
                  name="reviewer"
                  maxLength={80}
                  autoComplete="off"
                  spellCheck={false}
                />
              </label>
            )}
          </div>
          <div className="gst-picker">
            <label>
              Priority
              <select name="priority">
                <option value="">Keep priorities</option>
                {priorities.map((p) => (
                  <option key={p}>{p}</option>
                ))}
              </select>
            </label>
            <label>
              Resolution status
              <select
                value={status}
                onChange={(e) => setStatus(e.target.value)}
              >
                <option value="">Keep statuses</option>
                {states.map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
          </div>
          {status !== "Resolved" ? (
            <div className="gst-picker">
              <label>
                Deadline action
                <select value={date} onChange={(e) => setDate(e.target.value)}>
                  <option value="">Keep deadlines</option>
                  <option value="set">Set deadline</option>
                  <option value="clear">Clear deadlines</option>
                </select>
              </label>
              {date === "set" && (
                <label>
                  New deadline
                  <input type="date" required name="due" max="9999-12-31" />
                </label>
              )}
            </div>
          ) : (
            <p>Resolving clears all selected deadlines.</p>
          )}
          <label>
            Batch note
            <textarea
              name="note"
              required
              maxLength={600}
              autoComplete="off"
              spellCheck={false}
              placeholder="Record the reason on every selected case."
            />
          </label>
          <p>
            Resolved cases must move to Open first. If any case changed or a
            rule fails, nothing is saved.
          </p>
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <button className="primary">
            {busy ? "Applying…" : "Apply to " + positions.length + " selected"}
          </button>
        </fieldset>
      </form>
    </dialog>
  );
}
