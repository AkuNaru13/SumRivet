import { saveDownload } from "./downloads";
import { useEffect, useState } from "react";
import { Download, Settings2 } from "lucide-react";
import { request } from "./api";
import { priorities } from "./GstManagement";

type Policy = {
  version: number;
  effective: string;
  hours: Record<string, number>;
};
type Stats = {
  outstanding: number;
  overdue: number;
  dueSoon: number;
  breached: number;
  escalated: number;
  closures: number;
  met: number;
  missed: number;
  attainment: string | null;
  meanHours: string | null;
  medianHours: string | null;
};
type Period = Stats & {
  month: string;
  through: string;
  reviewers: (Stats & { reviewer: string })[];
};
type Pattern = {
  supplier: string;
  recipient: string;
  form: string;
  status: string;
  counts: number[];
  months: number;
  rows: number;
  valueTolerance: string;
  taxTolerance: string;
  engine: string;
};
type Overview = {
  periods: Period[];
  patterns: Pattern[];
  excluded: number;
  comparisons: number;
  generated: string;
};
const endpoint = "/reconcile/executive";
const config = "/reconcile/sla";
const percent = (rate: string | null) => (rate === null ? "—" : rate + "%");
const dateLabel = (ym: string) =>
  new Date(ym + "-01T12:00:00").toLocaleDateString("en-GB", {
    month: "short",
    year: "numeric",
  });

function Performance({ data }: { data: Overview }) {
  const [query, search] = useState("");
  const [vendor, filter] = useState("");
  const [limit, show] = useState(25);
  const [people, more] = useState(25);
  const current = data.periods[2];
  const reviewers = data.periods
    .flatMap((p) => p.reviewers.map((r) => ({ ...r, month: p.month })))
    .filter((r) =>
      (r.reviewer || "Unassigned")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
    )
    .sort(
      (a, b) =>
        a.reviewer.localeCompare(b.reviewer) || a.month.localeCompare(b.month),
    );
  const patterns = data.patterns.filter((r) =>
    [r.supplier, r.recipient, r.form, r.status].some((v) =>
      v.toLowerCase().includes(vendor.trim().toLowerCase()),
    ),
  );
  return (
    <>
      <section className="panel gst-report" aria-label="Service levels">
        <div className="gst-bar">
          <h2>Resolution performance</h2>
          <p>Through {current.through} · Local time</p>
        </div>
        <div className="case-totals">
          <span>
            <b>{percent(current.attainment)}</b>Met SLA · {current.met}/
            {current.closures}
          </span>
          <span>
            <b>{current.outstanding}</b>Outstanding
          </span>
          <span>
            <b>{current.dueSoon}</b>Due soon
          </span>
          <span>
            <b className={current.breached ? "case-late" : ""}>
              {current.breached}
            </b>
            Past SLA
          </span>
          <span>
            <b>{current.escalated}</b>Escalated
          </span>
          <span>
            <b>{current.overdue}</b>Overdue follow-ups
          </span>
        </div>
        <div className="exec-months">
          {data.periods.map((p) => (
            <div key={p.month}>
              <div className="gst-bar">
                <strong>{dateLabel(p.month)}</strong>
                <strong>{percent(p.attainment)}</strong>
              </div>
              <div className="exec-meter" aria-hidden="true">
                <span style={{ width: (p.attainment ?? 0) + "%" }} />
              </div>
              <p>
                {p.met} met · {p.missed} missed · {p.closures} closed
              </p>
              <p>
                Median {p.medianHours ?? "—"} h · {p.breached} past SLA
              </p>
            </div>
          ))}
        </div>
        <p>
          Each closure counts once. A dash means no closures. Past SLA includes
          escalated cases. Follow-up dates are tracked separately. Every saved
          comparison counts, including repeats.
        </p>
      </section>
      <section className="panel gst-report" aria-label="Reviewer trends">
        <div className="gst-bar">
          <h2>Reviewer trends</h2>
          <input
            aria-label="Find reviewer"
            type="search"
            value={query}
            placeholder="Find reviewer"
            onChange={(e) => {
              search(e.target.value);
              more(25);
            }}
          />
        </div>
        <p>
          Workload uses the label at cutoff. Resolution time includes waiting,
          from save or reopening to closure. Only months with work or closures
          appear.
        </p>
        {!reviewers.length ? (
          <p>No matching reviewer activity.</p>
        ) : (
          <div
            className="management-table"
            tabIndex={0}
            role="region"
            aria-label="Reviewer performance"
          >
            <table className="gst-trend">
              <thead>
                <tr>
                  {[
                    "Reviewer",
                    "Month",
                    "Open",
                    "Past SLA",
                    "Closures",
                    "Mean h",
                    "Median h",
                    "Met SLA",
                  ].map((h) => (
                    <th key={h} scope="col">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {reviewers.slice(0, people).map((r) => (
                  <tr key={r.month + r.reviewer}>
                    <th scope="row">{r.reviewer || <em>Unassigned</em>}</th>
                    <td>{dateLabel(r.month)}</td>
                    <td>{r.outstanding}</td>
                    <td>{r.breached}</td>
                    <td>{r.closures}</td>
                    <td>{r.meanHours ?? "—"}</td>
                    <td>{r.medianHours ?? "—"}</td>
                    <td>{percent(r.attainment)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {reviewers.length > people && (
          <button onClick={() => more(people + 25)}>Show more reviewers</button>
        )}
      </section>
      <section
        className="panel gst-report"
        aria-label="Recurring vendor discrepancies"
      >
        <div className="gst-bar">
          <h2>Recurring vendor discrepancies</h2>
          <input
            type="search"
            aria-label="Find vendor or finding"
            placeholder="GSTIN, form or finding"
            value={vendor}
            onChange={(e) => {
              filter(e.target.value);
              show(25);
            }}
          />
        </div>
        <p>
          Same finding in at least two of three statement months under the same
          settings. Latest save per recipient, form and month through the
          cutoff. {data.comparisons} comparisons · {data.excluded} ambiguous
          rows excluded. These patterns do not establish vendor fault.
        </p>
        {!patterns.length ? (
          <p>No matching recurring discrepancies.</p>
        ) : (
          <div
            className="management-table"
            tabIndex={0}
            role="region"
            aria-label="Vendor recurrence"
          >
            <table className="gst-trend">
              <thead>
                <tr>
                  <th scope="col">Supplier / recipient</th>
                  <th scope="col">Finding</th>
                  {data.periods.map((p) => (
                    <th key={p.month} scope="col">
                      {dateLabel(p.month)}
                    </th>
                  ))}
                  <th scope="col">Total rows</th>
                </tr>
              </thead>
              <tbody>
                {patterns.slice(0, limit).map((r, i) => (
                  <tr key={i}>
                    <th scope="row">
                      {r.supplier}
                      <p>{r.recipient}</p>
                    </th>
                    <td>
                      {r.status}
                      <p>
                        {r.form} · {r.engine}
                      </p>
                      <p>
                        Limits ₹{r.valueTolerance} / ₹{r.taxTolerance}
                      </p>
                    </td>
                    {r.counts.map((n, j) => (
                      <td key={j}>{n}</td>
                    ))}
                    <td>{r.rows}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {patterns.length > limit && (
          <button onClick={() => show(limit + 25)}>Show more findings</button>
        )}
      </section>
    </>
  );
}

export function GstExecutive({
  busy,
  working,
}: {
  busy: boolean;
  working: (v: boolean) => void;
}) {
  const [data, setData] = useState<Overview>();
  const [rules, setRules] = useState<Policy[]>([]);
  const [month, setMonth] = useState("");
  const [error, fail] = useState("");
  const [notice, notify] = useState("");
  const current = rules[0];
  const today = new Date();
  const max =
    today.getFullYear() + "-" + String(today.getMonth() + 1).padStart(2, "0");
  async function act(task: () => Promise<void>) {
    working(true);
    fail("");
    notify("");
    try {
      await task();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      working(false);
    }
  }
  async function load() {
    // Reuse only this mounted panel's targets while switching months.
    // Explicit refresh always reloads them, and successful edits replace them.
    const [next, targets]: [Overview, Policy[]] = await Promise.all([
      request(endpoint + "?month=" + encodeURIComponent(month)).then((r) =>
        r.json(),
      ),
      rules.length && data?.periods[2].month !== month
        ? rules
        : request(config).then((r) => r.json()),
    ]);
    setRules(targets);
    setData(next);
    setMonth(next.periods[2].month);
  }
  useEffect(() => {
    void act(load);
  }, []);
  async function update(form: FormData) {
    const hours = Object.fromEntries(
      priorities.map((p) => [p, Number(form.get(p))]),
    );
    if (priorities.some((p, i) => i > 0 && hours[p] < hours[priorities[i - 1]]))
      throw Error(
        "Targets must increase or stay equal from Urgent through Low.",
      );
    const updated: Policy = await (
      await request(config, "POST", { hours, version: current.version })
    ).json();
    if (updated.version === current.version) {
      notify("Targets are unchanged.");
      return;
    }
    setRules([updated, ...rules]);
    notify("Version " + updated.version + " saved for new and reopened cases.");
  }
  async function download() {
    const file = await request(
      endpoint + "?month=" + encodeURIComponent(month) + "&pdf=true",
    );
    await saveDownload(
      "SumRivet-executive-" + month + ".pdf",
      await file.blob(),
    );
  }
  const ready = data && data.periods[2].month === month;
  return (
    <div className="gst-view exec-view">
      <section className="panel gst-report" aria-label="Executive dashboard">
        <div className="gst-bar">
          <h2>Executive dashboard</h2>
          <div className="gst-actions">
            <input
              type="month"
              aria-label="Executive month"
              min="2000-01"
              max={max}
              value={month}
              disabled={busy}
              onChange={(e) => setMonth(e.target.value)}
            />
            <button
              disabled={busy || (!month && !!data)}
              onClick={() => void act(load)}
            >
              {ready ? "Refresh dashboard" : "View month"}
            </button>
            <button
              className="primary"
              disabled={busy || !ready}
              onClick={() => void act(download)}
            >
              <Download size={16} />
              Monthly PDF
            </button>
          </div>
        </div>
        <p>
          The PDF includes reviewer labels and masked vendors. It recalculates
          all rows, regardless of search. Keep it internal.
        </p>
        {current && (
          <details className="gst-help">
            <summary>
              <Settings2 size={16} /> SLA targets · Version {current.version}
            </summary>
            <form
              className="gst-view"
              key={current.version}
              onSubmit={(e) => {
                e.preventDefault();
                const values = new FormData(e.currentTarget);
                void act(() => update(values));
              }}
            >
              <p>
                Elapsed hours from save or reopening, including waiting time.
                New settings apply to future cycles. Changing priority keeps the
                original clock and target version.
              </p>
              <div className="case-buckets">
                {priorities.map((p) => (
                  <label key={p}>
                    {p} hours
                    <input
                      type="number"
                      name={p}
                      required
                      min={1}
                      max={8760}
                      step={1}
                      defaultValue={current.hours[p]}
                    />
                  </label>
                ))}
              </div>
              <div className="gst-bar">
                <p>
                  {sessionStorage.historyMode === "true"
                    ? "Saved in the encrypted workspace."
                    : "Temporary settings expire on close."}
                </p>
                <button disabled={busy}>Save targets</button>
              </div>
              {rules.length > 1 && (
                <details>
                  <summary>Target history</summary>
                  {rules.map((r) => (
                    <p key={r.version}>
                      v{r.version} ·{" "}
                      {r.effective
                        ? new Date(r.effective).toLocaleString()
                        : "Initial defaults"}{" "}
                      ·{" "}
                      {priorities
                        .map((p) => p + " " + r.hours[p] + " h")
                        .join(" / ")}
                    </p>
                  ))}
                </details>
              )}
            </form>
          </details>
        )}
        <p>
          Due soon at 80% of target. Breached after 100%. Escalated after 150%.
          Indicators stay local. Refresh to update.
        </p>
        {busy && <p role="status">Updating…</p>}
        {notice && <p role="status">{notice}</p>}
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
      </section>
      {ready && <Performance key={month} data={data} />}
    </div>
  );
}
