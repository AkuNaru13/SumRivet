import { useState, useEffect, useMemo, useRef } from "react";
import { Management, BulkEditor, priorities, states } from "./GstManagement";
import { request } from "./api";
import { GstEvidence } from "./GstEvidence";
import type { Result } from "./gstData";

type Summary = {
  id: string;
  period: string;
  form: string;
  created: string;
  recipient: string;
  age: number;
  bucket: string;
  outstanding: number;
  resolved: number;
  overdue: number;
  dueToday: number;
  unassigned: number;
};
type Dashboard = {
  today: string;
  items: Summary[];
  buckets: Record<string, number>;
};
type Entry = {
  priority: string;
  batch: string | null;
  version: number;
  status: string;
  due: string;
  reviewer: string;
  created: string;
  note: string;
};
type Case = {
  sla: { state: string; hours: number; version: number; deadline: string };
  position: number;
  finding: Result["rows"][number];
  current: Entry | null;
};
type Queue = { today: string; summary: Summary; rows: Case[] };
type Selection = { item: Case; events: Entry[] };

const aging = "/reconcile/aging";
const cases = (key: string) => "/reconcile/history/" + key + "/cases";
const title = (s: Summary) =>
  s.form +
  " · " +
  s.period.slice(0, 2) +
  "/" +
  s.period.slice(2) +
  " · " +
  s.recipient;
const stamp = (s: Summary) =>
  new Date(s.created).toLocaleString() + " · " + s.id.slice(0, 6);

function Totals({ items }: { items: Summary[] }) {
  return (
    <div className="case-totals">
      {(
        [
          "outstanding",
          "overdue",
          "dueToday",
          "unassigned",
          "resolved",
        ] as const
      ).map((field, i) => (
        <span key={field}>
          <b>{items.reduce((sum, s) => sum + s[field], 0)}</b>
          {["Outstanding", "Overdue", "Due today", "Unassigned", "Resolved"][i]}
        </span>
      ))}
    </div>
  );
}

function DashboardView({
  board,
  open,
}: {
  board: Dashboard;
  open: (key: string) => void;
}) {
  const [query, search] = useState("");
  const [bucket, choose] = useState("");
  const rows = board.items.filter(
    (s) =>
      title(s).toLowerCase().includes(query.trim().toLowerCase()) &&
      (!bucket || (s.outstanding > 0 && s.bucket === bucket)),
  );
  return (
    <>
      <Totals items={board.items} />
      <Management today={board.today} />
      <div className="gst-bar">
        <h3>Outstanding by age</h3>
        <p>Calendar days since save · {board.today}</p>
      </div>
      <div className="case-buckets">
        {["0–7", "8–30", "31–60", "61+"].map((k) => (
          <button
            key={k}
            aria-pressed={bucket === k}
            onClick={() => choose(bucket === k ? "" : k)}
          >
            {k} days <b>{board.buckets[k] ?? 0}</b>
          </button>
        ))}
      </div>
      <p>
        Each saved comparison counts separately, including repeats. Select an
        age range to narrow the list below.
      </p>
      {!board.items.length ? (
        <p>
          Choose Save to history on a GST comparison to start reviewing
          discrepancies.
        </p>
      ) : (
        <>
          <label>
            Find comparison
            <input
              type="search"
              placeholder="Recipient GSTIN, form or MM/YYYY"
              value={query}
              onChange={(e) => search(e.target.value)}
            />
          </label>
          {!rows.length && <p>No comparisons match this filter.</p>}
          {rows.map((s) => (
            <div className="gst-bar case-row" key={s.id}>
              <div>
                <strong>{title(s)}</strong>
                <p>
                  {stamp(s)} · {s.age} days old
                </p>
              </div>
              <div>
                <strong>{s.outstanding} outstanding</strong>
                <p>
                  {s.overdue} overdue · {s.resolved} resolved
                </p>
              </div>
              <button
                disabled={!s.outstanding && !s.resolved}
                onClick={() => open(s.id)}
              >
                View cases
              </button>
            </div>
          ))}
        </>
      )}
    </>
  );
}

function Editor({
  selection,
  form,
  close,
  saved,
}: {
  selection: Selection;
  form: string;
  close: () => void;
  saved: (data: FormData) => Promise<void>;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [error, fail] = useState("");
  const [saving, setSaving] = useState(false);
  const { item, events } = selection;
  const previous = events.at(-1);
  const closed = previous?.status === "Resolved";
  const [status, change] = useState(
    closed ? "Open" : (previous?.status ?? "Open"),
  );
  const finding = item.finding;
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog
      className="case-editor"
      ref={dialog}
      aria-labelledby="case-title"
      onCancel={(e) => {
        if (saving) e.preventDefault();
        else close();
      }}
    >
      <form
        className="gst-view"
        onSubmit={async (e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          setSaving(true);
          fail("");
          try {
            dialog.current?.close();
            await saved(data);
            close();
          } catch (err) {
            dialog.current?.showModal();
            fail((err as Error).message);
            setSaving(false);
          }
        }}
      >
        <div className="gst-bar">
          <h2 id="case-title">
            Case {item.position + 1} ·{" "}
            {(finding.book ?? finding.portal!).number}
          </h2>
          <button type="button" disabled={saving} onClick={close}>
            Cancel
          </button>
        </div>
        <p>
          {finding.status} · {finding.reason}
        </p>
        <p>
          SLA v{item.sla.version} · {item.sla.hours} h · {item.sla.state} ·
          Target {new Date(item.sla.deadline).toLocaleString()}
        </p>
        <details className="gst-help">
          <summary>Original evidence</summary>
          <GstEvidence r={finding} form={form} />
        </details>
        {closed && (
          <p>
            Resolved. Reopen with a reason before recording further changes.
          </p>
        )}
        <fieldset className="case-content" disabled={saving}>
          <div className="gst-grid">
            <label>
              Resolution status
              <select
                name="status"
                value={status}
                onChange={(e) => change(e.target.value)}
              >
                {(closed ? ["Open"] : states).map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
            <label>
              Assigned reviewer
              <input
                name="reviewer"
                autoComplete="off"
                spellCheck={false}
                required={status !== "Open"}
                maxLength={80}
                defaultValue={previous?.reviewer}
                placeholder="Local name"
              />
            </label>
            <label>
              Follow-up deadline
              <input
                type="date"
                name="due"
                min="0001-01-01"
                max="9999-12-31"
                required={status === "Waiting for vendor"}
                disabled={status === "Resolved"}
                defaultValue={previous?.due}
              />
            </label>
          </div>
          <label>
            Priority
            <select
              name="priority"
              defaultValue={previous?.priority ?? "Normal"}
            >
              {priorities.map((p) => (
                <option key={p}>{p}</option>
              ))}
            </select>
          </label>
          <label>
            Correction or update note
            <textarea
              required
              name="note"
              autoComplete="off"
              spellCheck={false}
              maxLength={600}
              rows={3}
              placeholder="What changed? Include the original and corrected details when applicable."
            />
          </label>
          <p>
            Resolving clears the deadline. Notes stay in this workspace. They
            never change source values or appear in exports.
          </p>
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <button className="primary" disabled={saving}>
            {saving ? "Saving…" : closed ? "Reopen case" : "Save update"}
          </button>
        </fieldset>
        <h3>Correction history</h3>
        {!events.length && <p>No updates yet.</p>}
        {events
          .slice()
          .reverse()
          .map((event) => (
            <div key={event.version} className="case-row">
              <strong>
                #{event.version} · {event.status} ·{" "}
                {event.reviewer || "Unassigned"} · {event.priority}
                {event.batch && " · Batch " + event.batch.slice(0, 8)}
              </strong>
              <p>
                {new Date(event.created).toLocaleString()} ·{" "}
                {event.due ? "Due " + event.due : "No deadline"}
              </p>
              <div className="case-note">{event.note}</div>
            </div>
          ))}
      </form>
    </dialog>
  );
}

type Pending = { positions: Set<number>; patch: Record<string, string> };

// Keep filters, selected positions and event versions tied to the confirmed queue.
function preview(item: Case, pending?: Pending) {
  if (!pending?.positions.has(item.position)) return item.current;
  const { reviewer, status, priority, due } = pending.patch;
  return {
    reviewer: reviewer ?? item.current?.reviewer ?? "",
    status: status ?? item.current?.status ?? "Open",
    priority: priority ?? item.current?.priority ?? "Normal",
    due: status === "Resolved" ? "" : (due ?? item.current?.due ?? ""),
  };
}

function projectedTotals(queue: Queue, pending?: Pending) {
  if (!pending) return queue.summary;
  const totals = { ...queue.summary };
  for (const item of queue.rows) {
    if (!pending.positions.has(item.position)) continue;
    for (const sign of [-1, 1]) {
      const state = sign === -1 ? item.current : preview(item, pending);
      if (state?.status === "Resolved") totals.resolved += sign;
      else {
        totals.outstanding += sign;
        if (!state?.reviewer) totals.unassigned += sign;
        if (state?.due && state.due < queue.today) totals.overdue += sign;
        if (state?.due === queue.today) totals.dueToday += sign;
      }
    }
  }
  return totals;
}

function Worklist({
  pending,
  queue,
  open,
  apply,
}: {
  pending?: Pending;
  apply: (targets: Case[], patch: Record<string, string>) => Promise<void>;
  queue: Queue;
  open: (item: Case) => void;
}) {
  const [query, search] = useState("");
  const [filter, choose] = useState("All");
  const [priority, classify] = useState("");
  const [selected, select] = useState<Set<number>>(new Set());
  const [editing, edit] = useState(false);
  useEffect(() => {
    select(new Set());
  }, [queue]);
  function reset() {
    select(new Set());
    move(0);
  }
  function toggle(items: Case[]) {
    const next = new Set(selected);
    const remove = items.every((i) => next.has(i.position));
    for (const item of items) {
      if (remove) next.delete(item.position);
      else next.add(item.position);
    }
    if (next.size <= 500) select(next);
  }
  const [page, move] = useState(0);
  const rows = useMemo(() => {
    const term = query.trim().toLowerCase();
    return queue.rows.filter(({ finding, current, sla }) => {
      if (priority && (current?.priority ?? "Normal") !== priority)
        return false;
      const state = current?.status ?? "Open";
      const due = current?.due;
      const match =
        filter === "All" ||
        filter === state ||
        filter === "SLA · " + sla.state ||
        (filter === "Past SLA" &&
          ["Breached", "Escalated"].includes(sla.state)) ||
        (state !== "Resolved" &&
          (filter === "Outstanding" ||
            (filter === "Unassigned" && !current?.reviewer) ||
            (filter === "Overdue" && due && due < queue.today) ||
            (filter === "Due today" && due === queue.today)));
      return (
        match &&
        (!term ||
          [
            current?.reviewer,
            finding.book?.number,
            finding.book?.supplier,
            finding.portal?.number,
            finding.portal?.supplier,
          ].some((x) => x?.toLowerCase().includes(term)))
      );
    });
  }, [queue, query, filter, priority]);
  const start =
    Math.min(page, Math.max(0, Math.ceil(rows.length / 15) - 1)) * 15;
  const visible = rows.slice(start, start + 15);
  const pageSelected = visible.every((r) => selected.has(r.position));
  const targets = rows.filter((r) => selected.has(r.position));
  return (
    <>
      <div>
        <h3>{title(queue.summary)}</h3>
        <p>
          {stamp(queue.summary)} · {queue.summary.age} days old · As of{" "}
          {queue.today}
        </p>
      </div>
      <Totals items={[projectedTotals(queue, pending)]} />
      <div className="gst-picker">
        <label>
          Find case
          <input
            type="search"
            placeholder="Invoice, supplier GSTIN or reviewer"
            value={query}
            onChange={(e) => {
              search(e.target.value);
              reset();
            }}
          />
        </label>
        <label>
          Case filter
          <select
            value={filter}
            onChange={(e) => {
              choose(e.target.value);
              reset();
            }}
          >
            {[
              "All",
              "Outstanding",
              "Overdue",
              "Due today",
              "Unassigned",
              ...states,
              "Past SLA",
              ...[
                "On track",
                "Due soon",
                "Breached",
                "Escalated",
                "Met",
                "Missed",
              ].map((s) => "SLA · " + s),
            ].map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </label>
        <label>
          Priority filter
          <select
            value={priority}
            onChange={(e) => {
              classify(e.target.value);
              reset();
            }}
          >
            <option value="">All priorities</option>
            {priorities.map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </label>
      </div>
      {rows.length > 0 && (
        <div className="gst-actions bulk-actions">
          <button
            disabled={
              !pageSelected &&
              selected.size +
                visible.filter((r) => !selected.has(r.position)).length >
                500
            }
            onClick={() => toggle(visible)}
          >
            {pageSelected ? "Deselect page" : "Select page"}
          </button>
          {rows.length > 15 && rows.length <= 500 && (
            <button
              onClick={() => select(new Set(rows.map((r) => r.position)))}
            >
              Select all {rows.length}
            </button>
          )}
          <span>{targets.length} selected · 500 max</span>
          {targets.length > 0 && (
            <>
              <button onClick={() => select(new Set())}>Clear selection</button>
              <button className="primary" onClick={() => edit(true)}>
                Bulk update
              </button>
            </>
          )}
        </div>
      )}
      {editing && (
        <BulkEditor
          positions={targets.map((t) => t.position)}
          close={() => edit(false)}
          save={async (patch) => {
            await apply(targets, patch);
            select(new Set());
            edit(false);
          }}
        />
      )}
      {!rows.length && <p>No discrepancies match this filter.</p>}
      {visible.map((item) => {
        const { finding, position } = item;
        const current = preview(item, pending);
        const entry = finding.book ?? finding.portal!;
        const due = current?.due;
        return (
          <div
            className="case-row case-line"
            key={position}
            data-selected={selected.has(position)}
          >
            <input
              type="checkbox"
              aria-label={"Select case " + (position + 1)}
              checked={selected.has(position)}
              disabled={!selected.has(position) && selected.size >= 500}
              onChange={() => toggle([item])}
            />
            <div>
              <strong>
                #{position + 1} · {entry.number}
              </strong>
              <p>
                {entry.supplier} · {finding.status}
              </p>
            </div>
            <div>
              <strong>{current?.status ?? "Open"}</strong> ·{" "}
              <span data-priority={current?.priority ?? "Normal"}>
                {current?.priority ?? "Normal"}
              </span>
              <p>{current?.reviewer || "Unassigned"}</p>
            </div>
            <div>
              {pending?.positions.has(position) ? (
                <strong>Saving changes…</strong>
              ) : (
                <>
                  <strong data-sla={item.sla.state}>
                    SLA · {item.sla.state}
                  </strong>
                  <p>
                    {new Date(item.sla.deadline).toLocaleString()} ·{" "}
                    {item.sla.hours} h
                  </p>
                </>
              )}
              <span className={due && due < queue.today ? "case-late" : ""}>
                {due
                  ? (due < queue.today
                      ? "Overdue · "
                      : due === queue.today
                        ? "Due today · "
                        : "Due · ") + due
                  : "No follow-up date"}
              </span>
            </div>
            <button onClick={() => open(item)}>Review case</button>
          </div>
        );
      })}
      {rows.length > 15 && (
        <div className="gst-bar">
          <button disabled={!start} onClick={() => move(start / 15 - 1)}>
            Previous
          </button>
          <span>
            {start + 1}–{Math.min(start + 15, rows.length)} of {rows.length}
          </span>
          <button
            disabled={start + 15 >= rows.length}
            onClick={() => move(start / 15 + 1)}
          >
            Next
          </button>
        </div>
      )}
    </>
  );
}

export function GstWorkflow({
  initial,
  working,
  busy,
}: {
  initial: string;
  working: (v: boolean) => void;
  busy: boolean;
}) {
  const [board, setBoard] = useState<Dashboard>();
  const [pending, setPending] = useState<Pending>();
  const [queue, setQueue] = useState<Queue>();
  const [selection, setSelection] = useState<Selection>();
  const [error, fail] = useState("");
  const [notice, notify] = useState("");
  async function load(key = "") {
    working(true);
    fail("");
    notify("");
    try {
      if (key) setQueue(await (await request(cases(key))).json());
      else {
        setBoard(await (await request(aging)).json());
        setQueue(undefined);
      }
    } catch (err) {
      fail((err as Error).message);
    } finally {
      working(false);
    }
  }
  useEffect(() => {
    void load(initial);
  }, []);
  async function edit(item: Case) {
    if (!queue) return;
    working(true);
    fail("");
    notify("");
    try {
      const events = await (
        await request(cases(queue.summary.id) + "/" + item.position)
      ).json();
      setSelection({ item, events });
    } catch (err) {
      fail((err as Error).message);
    } finally {
      working(false);
    }
  }
  async function apply(targets: Case[], patch: Record<string, string>) {
    if (!queue) return;
    await commit(
      { positions: new Set(targets.map((t) => t.position)), patch },
      "bulk",
      {
        targets: targets.map((t) => ({
          position: t.position,
          version: t.current?.version ?? 0,
        })),
        ...patch,
      },
      targets.length + " cases updated.",
    );
  }
  async function save(data: FormData) {
    if (!queue || !selection) return;
    const { item, events } = selection;
    const text = (key: string) => String(data.get(key) ?? "").trim();
    if (!text("note") || (!text("reviewer") && text("status") !== "Open"))
      throw Error(
        "Enter a note and assign a reviewer for active or resolved work.",
      );
    const patch = {
      priority: text("priority"),
      status: text("status"),
      reviewer: text("reviewer"),
      due: text("due"),
      note: text("note"),
    };
    await commit(
      { positions: new Set([item.position]), patch },
      String(item.position),
      { ...patch, version: events.at(-1)?.version ?? 0 },
      "Case " + (item.position + 1) + " updated.",
    );
  }
  async function commit(
    draft: Pending,
    suffix: string,
    data: unknown,
    message: string,
  ) {
    if (!queue) return;
    const path = cases(queue.summary.id);
    notify("");
    fail("");
    setPending(draft);
    working(true);
    try {
      await request(path + "/" + suffix, "POST", data);
      notify(message);
      try {
        setQueue(await (await request(path)).json());
      } catch {
        setQueue(undefined);
        setBoard(undefined);
        fail("Update saved. Refresh to load the latest cases.");
      }
    } finally {
      setPending(undefined);
      working(false);
    }
  }
  return (
    <section className="panel gst-report" aria-label="Discrepancy resolutions">
      <div className="gst-bar">
        <h2>{queue ? "Discrepancy queue" : "Aging dashboard"}</h2>
        <div className="gst-actions">
          {queue && (
            <button disabled={busy} onClick={() => void load()}>
              Aging dashboard
            </button>
          )}
          <button disabled={busy} onClick={() => void load(queue?.summary.id)}>
            Refresh
          </button>
        </div>
      </div>
      <p>
        Reviewer names are local labels. No notifications are sent.{" "}
        {sessionStorage.historyMode === "true"
          ? "Updates stay in this encrypted workspace."
          : "Updates expire when the session closes."}
      </p>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      {busy && !notice && (
        <p role="status">{pending ? "Saving changes…" : "Loading cases…"}</p>
      )}
      <fieldset className="case-content" disabled={busy}>
        {queue ? (
          <Worklist
            pending={pending}
            apply={apply}
            queue={queue}
            open={(item) => void edit(item)}
          />
        ) : (
          board && (
            <DashboardView board={board} open={(key) => void load(key)} />
          )
        )}
      </fieldset>
      {selection && queue && (
        <Editor
          selection={selection}
          form={queue.summary.form}
          saved={save}
          close={() => setSelection(undefined)}
        />
      )}
    </section>
  );
}
