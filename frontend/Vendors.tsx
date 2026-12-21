import { useEffect, useState } from "react";
import { ChevronRight, ArrowLeft } from "lucide-react";
import { request } from "./api";

type Invoice = {
  id: string;
  number: string;
  status: string;
  po: string | null;
};
type Vendor = {
  gstin: string;
  supplier: string;
  identityConflict: boolean;
  invoices: Invoice[];
  checked: number;
  failed: number;
  failureRate: string | null;
  score: string | null;
  issues: Record<string, number>;
  compared: number;
  matched: number;
  poRate: string | null;
  trend: { recent: string; earlier: string; size: number } | null;
};
type Data = {
  items: Vendor[];
  ungrouped: { id: string; supplier: string; number: string }[];
};
function rate(value: string | null) {
  return value === null ? "—" : value + "%";
}
function nameOf(v: Vendor) {
  return v.supplier || "Unnamed supplier";
}

export function Vendors({ open }: { open: (id: string) => Promise<void> }) {
  const [data, setData] = useState<Data>(),
    [selected, select] = useState(""),
    [error, fail] = useState(""),
    [attempt, retry] = useState(0);
  useEffect(() => {
    let active = true;
    request("/vendors")
      .then((r) => r.json())
      .then((d) => {
        if (active) setData(d);
      })
      .catch((e) => {
        if (active) fail(e.message);
      });
    return () => {
      active = false;
    };
  }, [attempt]);
  const v = data?.items.find((item) => item.invoices[0].id === selected);
  function jump(id: string) {
    fail("");
    open(id).catch((e) => fail(e.message));
  }
  return (
    <section className="vendors">
      {error && (
        <div className="row error-banner" role="alert">
          {error}
          <button
            onClick={() => {
              fail("");
              retry(attempt + 1);
            }}
          >
            Retry
          </button>
        </div>
      )}
      {!data && !error && <p role="status">Loading vendors…</p>}
      {v ? (
        <article>
          <button className="plain" onClick={() => select("")}>
            <ArrowLeft size={16} />
            All vendors
          </button>
          <div className="row vendor-title">
            <div>
              <h2>{nameOf(v)}</h2>
              <p>{v.gstin}</p>
            </div>
            <strong>
              {v.score === null ? "No current score" : v.score + " / 100"}
            </strong>
          </div>
          {v.identityConflict && (
            <p className="page-warning">
              Other invoices use this GSTIN with a different supplier name.
              Their scores are separate. Verify the original documents.
            </p>
          )}
          <dl>
            <div>
              <dt>Current validations</dt>
              <dd>
                {v.checked} of {v.invoices.length}
              </dd>
            </div>
            <div>
              <dt>Failed validation</dt>
              <dd>
                {v.checked
                  ? v.failed + " of " + v.checked + " · " + rate(v.failureRate)
                  : "No current checks"}
              </dd>
            </div>
            <div>
              <dt>Exact PO matches</dt>
              <dd>
                {v.compared
                  ? v.matched + " of " + v.compared + " · " + rate(v.poRate)
                  : "No comparable orders"}
              </dd>
            </div>
            <div>
              <dt>Pass rate by upload order</dt>
              <dd>
                {v.trend
                  ? rate(v.trend.earlier) +
                    " → " +
                    rate(v.trend.recent) +
                    " · " +
                    v.trend.size +
                    " per group"
                  : "Requires four checked invoices"}
              </dd>
            </div>
            <div>
              <dt>Vendor correction time</dt>
              <dd>Response dates unavailable</dd>
            </div>
          </dl>
          <h3>Invoices affected by each finding</h3>
          {Object.entries(v.issues).length ? (
            <dl>
              {Object.entries(v.issues).map(([issue, count]) => (
                <div key={issue}>
                  <dt>{issue}</dt>
                  <dd>{count}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p>
              {v.checked
                ? "No open findings on checked invoices."
                : "Validate an invoice to see findings."}
            </p>
          )}
          <h3>Source invoices</h3>
          {v.invoices.map((i) => (
            <button
              key={i.id}
              className="vendor-row"
              onClick={() => jump(i.id)}
            >
              <span>{i.number || "No number"}</span>
              <small>
                {i.status} · PO {i.po ?? "not compared"}
              </small>
              <ChevronRight size={16} />
            </button>
          ))}
        </article>
      ) : (
        data && (
          <>
            <h2>Vendor scorecards</h2>
            <p>
              Grouped by supplier GSTIN and name in this workspace. Select a
              supplier to inspect current results.
            </p>
            {data.items.map((item) => (
              <button
                className="vendor-row"
                key={item.invoices[0].id}
                onClick={() => select(item.invoices[0].id)}
              >
                <span>
                  {nameOf(item)}
                  <small>
                    {item.gstin}
                    {item.identityConflict ? " · Check name" : ""}
                  </small>
                </span>
                <span>
                  {item.score === null
                    ? "Awaiting checks"
                    : item.score + " / 100"}
                  <small>
                    {item.checked} of {item.invoices.length} checked
                  </small>
                </span>
                <ChevronRight size={16} />
              </button>
            ))}
            {!data.items.length && (
              <p>No invoices with a usable supplier GSTIN yet.</p>
            )}
            {data.ungrouped.length > 0 && (
              <>
                <h3>Check supplier GSTIN ({data.ungrouped.length})</h3>
                <p>
                  These invoices lack a standard GSTIN and are excluded from
                  scores.
                </p>
                {data.ungrouped.map((i) => (
                  <button
                    key={i.id}
                    className="vendor-row"
                    onClick={() => jump(i.id)}
                  >
                    <span>{i.supplier || "Unknown supplier"}</span>
                    <small>{i.number || "No number"}</small>
                    <ChevronRight size={16} />
                  </button>
                ))}
              </>
            )}
          </>
        )
      )}
      <details>
        <summary>How scores are calculated</summary>
        <p>
          The score is the percentage of currently checked invoices marked
          Validated. Failed and Needs review count against it. Each upload
          counts once, including duplicate uploads. Findings count affected
          invoices. Changing the document set or tolerance can clear checks.
        </p>
        <p>
          PO matching requires a unique reference, matching supplier and no
          conflicting GSTIN. Comparisons use zero tolerance. The score describes
          document quality, including extraction and reviewer changes. It does
          not establish supplier compliance or registration.
        </p>
      </details>
    </section>
  );
}
