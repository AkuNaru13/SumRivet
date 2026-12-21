import { useState } from "react";
import { Archive, FileSpreadsheet } from "lucide-react";
import type { Result } from "./gstData";

type Snapshot = Omit<Result, "rows"> & { id: string; created: string };
export type HistoryIndex = { persistent: boolean; items: Snapshot[] };
export type SavedComparison = {
  id: string;
  result: Result;
  vendors: Record<string, number>;
  previous:
    | (Pick<Snapshot, "id" | "created" | "period" | "counts"> & {
        delta: Record<string, number>;
      })
    | null;
};
const month = (p: string) => p.slice(0, 2) + "/" + p.slice(2);
const timestamp = (date: string) => new Date(date).toLocaleString();
const statuses = ["Mismatch", "Review", "Register only", "Statement only"];

export function GstHistory({
  index,
  detail,
  select,
  resolve,
  restore,
  download,
  busy,
}: {
  index: HistoryIndex;
  detail?: SavedComparison;
  select: (id: string) => void;
  resolve: (id: string) => void;
  restore: (file: File) => void;
  download: (type: "archive" | "supplier", supplier?: string) => void;
  busy: boolean;
}) {
  const [vendor, choose] = useState("");
  const result = detail?.result;
  const previous = detail?.previous;
  const vendors = Object.entries(detail?.vendors ?? {});
  const count = vendors.reduce((sum, [, n]) => sum + n, 0);
  const internal =
    statuses.reduce((sum, s) => sum + (result?.counts[s] ?? 0), 0) - count;
  return (
    <section className="panel gst-report" aria-label="Reconciliation history">
      <div className="gst-bar">
        <h2>Saved comparisons</h2>
        <div className="gst-actions">
          {detail && (
            <button disabled={busy} onClick={() => resolve(detail.id)}>
              Review discrepancies
            </button>
          )}
          {index.persistent && (
            <button
              disabled={busy || !detail}
              onClick={() => download("archive")}
            >
              <Archive size={16} />
              Download encrypted archive
            </button>
          )}
        </div>
      </div>
      <p>
        {index.persistent
          ? "Encrypted archives open only in this retained workspace. Importing adds a saved comparison and keeps existing versions. Reviewer updates stay out of archives."
          : "Temporary history ends when you close the session. Open a retained workspace for encrypted archives."}
      </p>
      <div className="gst-picker">
        <label>
          Saved comparison
          <select
            disabled={busy || !index.items.length}
            value={detail?.id ?? ""}
            onChange={(e) => select(e.target.value)}
          >
            {!detail && (
              <option value="" disabled>
                {index.items.length
                  ? "Select a comparison"
                  : "No saved comparisons"}
              </option>
            )}
            {index.items.map((x) => (
              <option key={x.id} value={x.id}>
                {month(x.period)} · {x.form} · {x.recipient} ·{" "}
                {timestamp(x.created)} · {x.id.slice(0, 6)}
              </option>
            ))}
          </select>
        </label>
        {index.persistent && (
          <label>
            Import archive (.srgst)
            <input
              type="file"
              accept=".srgst"
              disabled={busy}
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file) restore(file);
              }}
            />
          </label>
        )}
      </div>
      {!index.items.length && (
        <p>
          Run a comparison and choose Save to history to keep its findings and
          evidence.
        </p>
      )}
      {result && detail && (
        <>
          <p>
            {result.engine} · Value tolerance ₹{result.valueTolerance} · Tax
            tolerance ₹{result.taxTolerance}
          </p>
          <div className="gst-bar">
            <h3>Monthly discrepancies</h3>
            {previous && (
              <button
                className="plain"
                disabled={busy}
                onClick={() => select(previous.id)}
              >
                Open {month(previous.period)} baseline
              </button>
            )}
          </div>
          {previous ? (
            <p>
              Compared with the latest compatible save for{" "}
              {month(previous.period)} ({timestamp(previous.created)}). Counts
              include separate amendment and duplicate rows.
            </p>
          ) : (
            <p>
              No prior month with the same recipient, form, engine and
              tolerances. Dashes mean no comparison is available.
            </p>
          )}
          <div
            className="gst-trend-scroll"
            role="region"
            aria-label="Monthly discrepancy counts"
          >
            <table className="gst-trend">
              <thead>
                <tr>
                  <th scope="col">Finding</th>
                  <th scope="col">
                    {previous ? month(previous.period) : "Prior"}
                  </th>
                  <th scope="col">{month(result.period)}</th>
                  <th scope="col">Change</th>
                </tr>
              </thead>
              <tbody>
                {statuses.map((status) => {
                  const delta = previous?.delta[status];
                  return (
                    <tr key={status}>
                      <th scope="row">{status}</th>
                      <td>{previous ? (previous.counts[status] ?? 0) : "—"}</td>
                      <td>{result.counts[status] ?? 0}</td>
                      <td>
                        {delta === undefined
                          ? "—"
                          : (delta > 0 ? "+" : "") + delta}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <h3>Vendor follow-up</h3>
          {vendors.length ? (
            <div className="gst-picker">
              <label>
                Supplier GSTIN
                <select
                  disabled={busy}
                  value={vendor}
                  onChange={(e) => choose(e.target.value)}
                >
                  <option value="">Choose a supplier</option>
                  {vendors.map(([id, n]) => (
                    <option key={id} value={id}>
                      {id} · {n} {n === 1 ? "row" : "rows"}
                    </option>
                  ))}
                </select>
              </label>
              <button
                disabled={busy || !vendor}
                onClick={() => download("supplier", vendor)}
              >
                <FileSpreadsheet size={16} />
                Download follow-up
              </button>
            </div>
          ) : (
            <p>No discrepancies with an unambiguous supplier.</p>
          )}
          <p>
            {internal > 0 &&
              internal +
                " rows with uncertain supplier identity stay internal. "}
            Follow-up Excel files include resolved findings for the selected
            supplier. Review locally before sharing. Nothing is sent
            automatically.
          </p>
        </>
      )}
    </section>
  );
}
