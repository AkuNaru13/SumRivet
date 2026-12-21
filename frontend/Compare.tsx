import { Files } from "lucide-react";
import { useRef, useState } from "react";
import { request } from "./api";
import type { Item } from "./DocumentHistory";
import type { Doc } from "./Review";

import { SourcePage } from "./SourcePage";
type Evidence = {
  id: string;
  revision: number;
  title: string;
  page: number | null;
  box: number[] | null;
  key: string;
  value: string;
  raw: string | null;
  edited: boolean;
};
type Match = {
  engine: string;
  reviews: number;
  findings: {
    label: string;
    detail: string;
    status: string;
    evidence: Evidence[];
  }[];
};

function Findings({ match }: { match: Match }) {
  const [active, setActive] = useState<Evidence>();
  const dialog = useRef<HTMLDialogElement>(null);
  return (
    <div className="match-findings">
      <h3 role="status">
        {match.reviews === 0
          ? "Within selected limits"
          : match.reviews + " to review"}{" "}
        · {match.engine}
      </h3>
      <p>
        Review only. This comparison covers the selected receipts. It does not
        reserve deliveries, check other invoices against them or change the
        invoice report.
      </p>
      {match.findings.map((row, i) => (
        <article key={i} className={"difference " + row.status}>
          <b>
            {row.label} · {row.status === "review" ? "Review" : "Within limits"}
          </b>
          <p>{row.detail}</p>
          <div className="match-links">
            {row.evidence.map((source, j) => {
              const label = source.title + " · " + source.key.split(".").pop();
              return source.page ? (
                <button
                  key={j}
                  type="button"
                  onClick={() => {
                    setActive(source);
                    dialog.current?.showModal();
                  }}
                >
                  {label} · {source.value || "Page " + source.page}
                </button>
              ) : (
                <small key={j}>
                  {label} · {source.value || "Missing"} · No highlight
                </small>
              );
            })}
          </div>
        </article>
      ))}
      <dialog
        className="match-source"
        ref={dialog}
        aria-labelledby="evidence-title"
        onClose={() => setActive(undefined)}
      >
        <div className="row">
          <h2 id="evidence-title">
            {active?.title} · Page {active?.page}
          </h2>
          <button onClick={() => dialog.current?.close()}>
            Close evidence
          </button>
        </div>
        {active?.page && (
          <>
            <p>
              {active.key} · Revision {active.revision} ·{" "}
              {active.raw ?? "No source value"}
              {active.edited && " · Reviewed " + (active.value || "empty")}
            </p>
            <SourcePage
              key={active.id + "-" + active.page}
              id={active.id}
              page={active.page}
              box={active.box}
              alt={active.title + " source page"}
            />
          </>
        )}
      </dialog>
    </div>
  );
}
type Difference = {
  label: string;
  invoice: string;
  order: string;
  delta: string;
  status: string;
};
export function Compare({ doc, items }: { doc: Doc; items: Item[] }) {
  const orders = items.filter((item) => item.kind === "po");
  const receipts = items.filter((item) => item.kind === "grn");
  const [id, setId] = useState(""),
    [tolerance, setTolerance] = useState("0.00");
  const [rows, setRows] = useState<Difference[]>([]),
    [busy, setBusy] = useState(false),
    [error, fail] = useState("");
  const [selected, choose] = useState<string[]>([]);
  const [quantity, limit] = useState("0");
  const [match, show] = useState<Match>();
  function reset() {
    setRows([]);
    show(undefined);
    fail("");
  }
  async function compare() {
    try {
      reset();
      if (
        selected.length &&
        ![quantity, tolerance].every((value) =>
          /^(?:[0-9]{1,2}(?:\.[0-9]{1,2})?|100(?:\.00?)?)$/.test(value),
        )
      ) {
        fail(
          "Enter both tolerances from 0 to 100 with up to two decimal places.",
        );
        return;
      }
      setBusy(true);
      const order = orders.find((o) => o.id === id);
      if (!order) return;
      if (selected.length) {
        const ref = ({ id, revision }: Item) => ({ id, revision });
        const response = await request(
          "/documents/" + doc.id + "/three-way",
          "POST",
          {
            revision: doc.revision,
            order: ref(order),
            receipts: receipts.filter((r) => selected.includes(r.id)).map(ref),
            quantityPercent: quantity,
            priceINR: tolerance,
          },
        );
        show(await response.json());
        return;
      }
      const response = await request(
        "/documents/" + doc.id + "/compare",
        "POST",
        {
          revision: doc.revision,
          poId: id,
          poRevision: order.revision,
          tolerance,
        },
      );
      setRows((await response.json()).differences);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!orders.length && !error)
    return (
      <p className="panel">
        Upload a purchase order and goods receipt notes in Workspace to compare
        this invoice.
      </p>
    );
  return (
    <section className="panel match-panel" aria-label="Document matching">
      <h2>
        <Files size={18} />
        {selected.length ? "Three-way match" : "Compare purchase order"}
      </h2>
      <label>
        Order
        <select
          disabled={busy}
          value={id}
          onChange={(e) => {
            reset();
            setId(e.target.value);
          }}
        >
          <option value="">Choose order</option>
          {orders.map((o) => (
            <option key={o.id} value={o.id}>
              {o.supplier} · {o.number} · {o.id.slice(0, 8)}
            </option>
          ))}
        </select>
      </label>
      {receipts.length ? (
        <fieldset disabled={busy}>
          <legend>Goods receipts · {selected.length} selected</legend>
          <p>
            Choose only deliveries for this invoice. Confirm the order is
            approved and enter matching units on all documents.
          </p>
          <div className="receipt-choices">
            {receipts.map((r, i) => (
              <label key={r.id}>
                <input
                  type="checkbox"
                  checked={selected.includes(r.id)}
                  onChange={(e) => {
                    reset();
                    choose(
                      e.target.checked
                        ? [...selected, r.id]
                        : selected.filter((item) => item !== r.id),
                    );
                  }}
                />
                <span>
                  {selected.includes(r.id)
                    ? "GRN " +
                      receipts
                        .slice(0, i + 1)
                        .filter((item) => selected.includes(item.id)).length +
                      " · "
                    : ""}
                  {r.number || "No GRN number"} ·{" "}
                  {r.supplier || "Unknown supplier"} · {r.id.slice(-8)}
                </span>
              </label>
            ))}
          </div>
        </fieldset>
      ) : (
        <p>Upload a goods receipt note to enable three-way matching.</p>
      )}
      {selected.length > 0 && (
        <>
          <p>
            Use 0 for exact matching or enter up to 100 with two decimal places.
            Partial deliveries always need review.
          </p>
          <label>
            Quantity tolerance (%)
            <input
              disabled={busy}
              inputMode="decimal"
              value={quantity}
              onChange={(e) => {
                reset();
                limit(e.target.value);
              }}
            />
          </label>
        </>
      )}
      <label>
        {selected.length ? "Unit price tolerance (INR)" : "INR tolerance"}
        <input
          disabled={busy}
          inputMode="decimal"
          value={tolerance}
          onChange={(e) => {
            reset();
            setTolerance(e.target.value);
          }}
        />
      </label>
      <button disabled={!id || busy} onClick={compare}>
        {busy
          ? "Comparing…"
          : selected.length
            ? "Match three ways"
            : "Compare order"}
      </button>
      {error && <p role="alert">{error}</p>}
      {match && <Findings match={match} />}
      {rows.length > 0 && (
        <>
          <p>
            Quantities must match exactly. Confirm both currencies before
            comparing amounts. Review partial deliveries separately. This
            comparison is separate from the invoice report.
          </p>
          {rows.map((r, i) => (
            <div className={"difference " + r.status} key={i}>
              <b>
                {r.label} · {r.status}
              </b>
              <p>
                Invoice {r.invoice || "—"} · PO {r.order || "—"}{" "}
                {r.delta && " · Δ " + r.delta}
              </p>
            </div>
          ))}
        </>
      )}
    </section>
  );
}
