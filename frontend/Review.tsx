import { saveDownload } from "./downloads";
import { SourcePage } from "./SourcePage";
import type { Item } from "./DocumentHistory";
import { Compare } from "./Compare";
import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ChevronDown,
  ChevronRight,
  FileText,
  ZoomIn,
  ZoomOut,
  Settings2,
  History,
  LoaderCircle,
  CheckCircle2,
  Download,
  FileSearch,
  AlertTriangle,
  XCircle,
  ScanLine,
} from "lucide-react";
import { request } from "./api";

type HsnMode = "off" | "unknown" | "upTo5Cr" | "over5Cr";
type Field = {
  chargeLabel?: string;
  pageWarnings?: { page: number; detail: string }[];
  candidates?: { raw: string; page: number; box: number[] }[];
  status: string;
  raw: string | null;
  corrected?: string;
  box: number[] | null;
  page: number | null;
};
type Finding = {
  candidate?: string;
  candidateRevision?: number;
  label: string;
  key: string;
  page?: number | null;
  status: string;
  detail: string;
};
function FindingDetail({ detail }: { detail: string }) {
  // Display the engine's exact strings. Other rule messages remain verbatim.
  const match =
    /^Expected ([0-9,.]+) · Reviewed ([0-9,.]+) · Difference ([+-][0-9,.]+)$/.exec(
      detail,
    );
  if (!match) return <span>{detail}</span>;
  return (
    <span className="amount-check">
      {["Expected", "Reviewed", "Difference"].map((name, i) => (
        <span key={name}>
          {name} <strong>{match[i + 1]}</strong>
        </span>
      ))}
    </span>
  );
}
export type Doc = {
  id: string;
  pages: number;
  kind: string;
  revision: number;
  fields: Record<string, Field>;
  result: null | {
    policy?: { version: number };
    hsn?: { version: string; mode: HsnMode; minimumDigits: number | null };
    gstinChecksum?: string | null;
    engineVersion: string;
    tolerance: string;
    runId: string;
    status: string;
    checks: Finding[];
  };
};
const names: Record<string, string> = {
  number: "Invoice number",
  date: "Invoice date",
  due: "Due date",
  currency: "Currency",
  po: "PO number",
  invoiceRef: "Invoice reference",
  supplier: "Supplier",
  supplierAddress: "Supplier address",
  buyerAddress: "Buyer address",
  buyer: "Buyer",
  pan: "PAN",
  supplierGSTIN: "Supplier GSTIN",
  buyerGSTIN: "Buyer GSTIN",
  base: "Taxable amount",
  cgstRate: "Printed CGST rate",
  sgstRate: "Printed SGST rate",
  igstRate: "Printed IGST rate",
  cgst: "CGST",
  sgst: "SGST",
  igst: "IGST",
  tax: "Total tax",
  total: "Grand total",
};
function label(key: string) {
  const itemTax = /^line\.(\d+)\.(cgst|sgst|igst)$/.exec(key);
  if (itemTax)
    return (
      "Item " + (Number(itemTax[1]) + 1) + " · " + itemTax[2].toUpperCase()
    );
  return (
    names[key] ??
    key.replace(/line\.(\d+)\./, (_, n) => "Item " + (Number(n) + 1) + " · ")
  );
}
// Sort whole rows so missing cells stay with their item and manual rows stay last.
function itemKeys(fields: Doc["fields"]) {
  const rows = new Map<string, string[]>();
  for (const key of Object.keys(fields)) {
    const row = fields[key].chargeLabel ? key : key.match(/^line\.\d+\./)?.[0];
    if (!row) continue;
    if (!rows.has(row)) rows.set(row, []);
    rows.get(row)?.push(key);
  }
  return [...rows.values()]
    .map((keys) => {
      const source = keys.map((key) => fields[key]).find((f) => f.box);
      return { keys, page: source?.page ?? Infinity, y: source?.box?.[1] ?? 0 };
    })
    .sort((a, b) => a.page - b.page || a.y - b.y)
    .flatMap((row) => row.keys);
}

export function Review({
  initial,
  queue,
  openDocument,
  items,
  back,
}: {
  initial: Doc;
  queue?: Item[];
  openDocument: (id: string) => Promise<void>;
  items: Item[] | undefined;
  back: () => void;
}) {
  const [doc, update] = useState(initial),
    [changes, edit] = useState<Record<string, string>>({}),
    [focus, select] = useState(initial.kind === "grn" ? "number" : "total");
  const [error, fail] = useState(""),
    [busy, setBusy] = useState(false),
    [format, setFormat] = useState("pdf");
  const [history, setHistory] = useState<
    { format: string; created: string }[] | null
  >();

  const path = "/documents/" + doc.id;
  const [additionalLines, setAdditionalLines] = useState(0);
  const dirty = additionalLines > 0 || Object.keys(changes).length > 0;
  const [hsnMode, setHsnMode] = useState<HsnMode>(
    initial.result?.hsn?.mode ?? "off",
  );
  const [gstinChecksum, setGstinChecksum] = useState(
    Boolean(initial.result?.gstinChecksum),
  );
  const modeChanged =
    (doc.result?.hsn?.mode ?? "off") !== hsnMode ||
    Boolean(doc.result?.gstinChecksum) !== gstinChecksum;
  const result = dirty || modeChanged ? null : doc.result;
  const resultsPanel = useRef<HTMLElement>(null);
  const pendingFocus = useRef<Doc["result"]>(null);
  useEffect(() => {
    if (result && pendingFocus.current === result) {
      pendingFocus.current = null;
      resultsPanel.current?.focus();
    }
  }, [result]);
  const receipt = doc.kind === "grn";
  const lineKeys = Object.keys(doc.fields).filter((k) => k.startsWith("line."));
  const lineCount = lineKeys.filter((k) => k.endsWith(".description")).length;
  const fields = { ...doc.fields };
  for (let i = lineCount; i < lineCount + additionalLines; i++) {
    for (const name of [
      "description",
      "hsn",
      "quantity",
      "unit",
      ...(receipt ? ["returned"] : []),
      "price",
      "discount",
      "base",
    ]) {
      fields["line." + i + "." + name] = {
        raw: null,
        status: "manual",
        page: null,
        box: null,
      };
    }
  }
  function addItem() {
    const key = "line." + (lineCount + additionalLines) + ".description";
    setAdditionalLines(additionalLines + 1);
    requestAnimationFrame(() => document.getElementById(key)?.focus());
  }
  function undoItem() {
    const prefix = "line." + (lineCount + additionalLines - 1) + ".";
    if (focus.startsWith(prefix)) select("total");
    edit(
      Object.fromEntries(
        Object.entries(changes).filter(([key]) => !key.startsWith(prefix)),
      ),
    );
    setAdditionalLines(additionalLines - 1);
  }
  const [page, setPage] = useState(1);
  const pageWarning = fields.total.pageWarnings?.find((w) => w.page === page);
  const box = fields[focus]?.page === page ? fields[focus].box : null;
  async function execute(task: () => Promise<void>) {
    fail("");
    setBusy(true);
    try {
      await task();
    } catch (err) {
      fail((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function validate() {
    return execute(async () => {
      let revision = doc.revision;
      if (dirty) {
        const saved: Doc = await (
          await request(path + "?includeDocument=true", "PATCH", {
            revision,
            changes,
            additionalLines,
          })
        ).json();
        revision = saved.revision;
        setAdditionalLines(0);
        update(saved);
        edit({});
      }
      if (doc.kind !== "invoice") return;
      update((current) => ({ ...current, result: null }));
      const result = await (
        await request(path + "/validate", "POST", {
          revision,
          profileVersion: "INR-1",
          hsnMode,
          gstinChecksum,
        })
      ).json();
      pendingFocus.current = result;
      update((current) => ({ ...current, result }));
    });
  }
  function decide(c: Finding, decision: string) {
    const reason = prompt(
      "Record a reason for this decision. Exact file matches remain flagged.",
    );
    if (!reason) return;
    return execute(async () => {
      await request(
        "/matches/" + c.candidate,
        "PATCH",
        {
          document: doc.id,
          candidateRevision: c.candidateRevision,
          decision,
          reason,
        },
        { "If-Match": String(doc.revision) },
      );
      update((current) => ({ ...current, result: null }));
      const result = await (
        await request(path + "/validate", "POST", {
          revision: doc.revision,
          profileVersion: "INR-1",
          hsnMode,
          gstinChecksum,
        })
      ).json();
      update({ ...doc, result });
    });
  }
  const exportsPanel = useRef<HTMLDetailsElement>(null);
  async function refreshExports() {
    setHistory(undefined);
    try {
      setHistory((await (await request(path + "/exports")).json()).items);
    } catch {
      setHistory(null);
    }
  }
  function download(type = format) {
    return execute(async () => {
      const file = await request(path + "/exports", "POST", {
        format: type,
        revision: doc.revision,
        runId: result?.runId,
      });
      await saveDownload(
        type === "zip"
          ? "SumRivet_AuditPack_" + result?.runId + "_r" + doc.revision + ".zip"
          : "sumrivet-r" + doc.revision + "." + type,
        await file.blob(),
      );
      if (exportsPanel.current?.open) await refreshExports();
    });
  }
  const [zoom, setZoom] = useState(false);
  const lines = itemKeys(fields);
  const groups: Record<string, string[]> = receipt
    ? {
        Details: [
          "number",
          "date",
          "po",
          "invoiceRef",
          "supplier",
          "supplierGSTIN",
          "buyer",
          "buyerGSTIN",
        ].filter((k) => k in fields),
        Items: lines.filter((k) =>
          /\.(description|hsn|unit|quantity|returned)$/.test(k),
        ),
      }
    : {
        Amounts: [
          "base",
          "cgstRate",
          "cgst",
          "sgstRate",
          "sgst",
          "igstRate",
          "igst",
          "tax",
          "total",
        ].filter((key) => key in fields),
        Items: lines,
        Details: ["number", "date", "due", "currency", "po"],
        Parties: [
          "supplier",
          "supplierGSTIN",
          "pan",
          "supplierAddress",
          "buyer",
          "buyerGSTIN",
          "buyerAddress",
        ],
      };
  function fieldLabel(key: string) {
    if (receipt) {
      if (key === "number") return "GRN number";
      if (key === "date") return "Receipt date";
      if (key.endsWith(".quantity"))
        return label(key).replace("quantity", "received quantity");
    }
    return label(key);
  }
  const position = queue?.findIndex((item) => item.id === doc.id) ?? -1;
  function canLeave() {
    return !(dirty || modeChanged) || confirm("Leave without saving changes?");
  }
  function move(offset: number) {
    const target = queue?.[position + offset];
    if (target && canLeave()) void execute(() => openDocument(target.id));
  }
  return (
    <>
      <div className="row review-navigation">
        <button
          className="plain"
          disabled={busy}
          onClick={() => {
            if (canLeave()) back();
          }}
        >
          <ArrowLeft size={16} /> All documents
        </button>
        {queue && queue.length > 1 && position >= 0 && (
          <div className="actions" role="group" aria-label="Review queue">
            <button
              disabled={busy || position === 0}
              aria-label="Previous document"
              onClick={() => move(-1)}
            >
              <ArrowLeft size={16} />
              Previous
            </button>
            <span>
              {position + 1} of {queue.length}
            </span>
            <button
              disabled={busy || position === queue.length - 1}
              aria-label="Next document"
              onClick={() => move(1)}
            >
              Next
              <ArrowRight size={16} />
            </button>
          </div>
        )}
      </div>
      <div className="row heading">
        <div>
          <h1 tabIndex={-1}>
            {receipt
              ? "Goods receipt review"
              : doc.kind === "po"
                ? "Purchase order review"
                : "Invoice review"}
          </h1>
          <p>
            {receipt
              ? "Goods receipt note"
              : doc.kind === "po"
                ? "Purchase order"
                : "Invoice"}{" "}
            ·{" "}
            {(doc.kind === "po" && (fields.po.corrected ?? fields.po.raw)) ||
              fields.number.corrected ||
              fields.number.raw ||
              doc.id.slice(0, 8)}{" "}
            · Revision {doc.revision}
          </p>
        </div>
        <button className="primary" disabled={busy} onClick={validate}>
          {busy ? (
            <LoaderCircle className="spinner" size={18} />
          ) : (
            <ScanLine size={18} />
          )}
          {receipt
            ? "Save receipt"
            : doc.kind === "po"
              ? "Save order"
              : dirty
                ? "Save & validate"
                : "Validate invoice"}
        </button>
      </div>
      {dirty && (
        <p className="unsaved" role="status">
          Unsaved changes ·{" "}
          {receipt
            ? "Save the receipt to keep your edits."
            : doc.kind === "po"
              ? "Save the order to keep your edits."
              : "Save and validate to refresh the report."}
        </p>
      )}
      {error && <p role="alert">{error}</p>}
      <div className="split">
        <section className="paper panel" id="original" tabIndex={-1}>
          <div className="row">
            <h2>
              <FileText size={18} />
              Original document
            </h2>
            <button aria-pressed={zoom} onClick={() => setZoom(!zoom)}>
              {zoom ? <ZoomOut size={16} /> : <ZoomIn size={16} />}
              {zoom ? "Fit page" : "Zoom"}
            </button>
            <small>
              Page {page} of {doc.pages}
            </small>
          </div>
          {pageWarning && (
            <p className="review page-warning" role="status">
              <AlertTriangle size={18} aria-hidden="true" />
              <span>
                <strong>Check page {page}.</strong> {pageWarning.detail}
              </span>
            </p>
          )}
          <div className={zoom ? "zoom" : "fit"}>
            <SourcePage key={page} id={doc.id} page={page} box={box} />
          </div>
          <div className="source">
            <div>
              <strong>{fields[focus].chargeLabel ?? fieldLabel(focus)}</strong>
              <span>
                {fields[focus].status}
                {fields[focus].page != null && " · Page " + fields[focus].page}
              </span>
            </div>
            <b>{fields[focus].raw ?? "No source value"}</b>
          </div>
          {fields[focus].candidates?.map((entry, index) => (
            <p key={index}>
              Page {entry.page} · {entry.raw}
            </p>
          ))}
          <div className="row">
            {doc.pages > 1 && (
              <button disabled={page === 1} onClick={() => setPage(page - 1)}>
                Previous
              </button>
            )}
            <button
              className="plain"
              disabled={busy}
              onClick={() =>
                execute(async () => {
                  const file = await request(path + "/original");
                  const ext = file.headers.get("Content-Type")?.split("/")[1];
                  await saveDownload("original." + ext, await file.blob());
                })
              }
            >
              <Download size={16} /> Download original
            </button>
            {doc.pages > 1 && (
              <button
                disabled={page === doc.pages}
                onClick={() => setPage(page + 1)}
              >
                Next
              </button>
            )}
            <button
              className="plain"
              onClick={() => document.getElementById(focus)?.focus()}
            >
              Back to field
            </button>
          </div>
        </section>
        <div className="stack" id="editor">
          <div className="mobile mobile-jump">
            <button
              onClick={() => document.getElementById("original")?.focus()}
            >
              <FileText size={16} />
              View source
            </button>
            <button onClick={() => document.getElementById("fields")?.focus()}>
              Review fields
            </button>
          </div>
          {receipt && (
            <p className="panel">
              Check the PO reference, units and quantities against the original.
              Enter gross receipts and any returns separately. Open an invoice
              to compare deliveries.
            </p>
          )}
          {doc.kind === "po" && (
            <p className="panel">
              Save any changes here. Open an invoice to compare this order.
            </p>
          )}
          {result && (
            <section
              ref={resultsPanel}
              className="panel results"
              aria-live="polite"
              tabIndex={-1}
            >
              <div className="row">
                <h2>{result.status}</h2>
                <small>
                  {result.engineVersion} ·{" "}
                  {(fields.currency.corrected ?? fields.currency.raw) === "INR"
                    ? "₹"
                    : ""}
                  {result.tolerance} tolerance
                </small>
              </div>
              {result.policy && (
                <p>Workspace policy v{result.policy.version} · Review only</p>
              )}
              {result.hsn && result.hsn.mode !== "off" && (
                <p>
                  {result.hsn.version} ·{" "}
                  {result.hsn.minimumDigits
                    ? "Selected minimum of " +
                      result.hsn.minimumDigits +
                      " digits"
                    : "Turnover unconfirmed"}
                </p>
              )}
              {["failed", "review", "passed"].map((s) => {
                const checks = result.checks.filter((c) => c.status === s);
                if (!checks.length) return null;
                const rows = checks.map((c, i) => (
                  <button
                    key={s + i}
                    className={"finding " + s}
                    onClick={() => {
                      if (c.label === "Page coverage" && c.page) {
                        setPage(c.page);
                        document.getElementById("original")?.focus();
                        return;
                      }
                      document.getElementById(c.key)?.focus();
                      if (c.page) setPage(c.page);
                    }}
                  >
                    {s === "passed" ? (
                      <CheckCircle2 />
                    ) : s === "failed" ? (
                      <XCircle />
                    ) : (
                      <AlertTriangle />
                    )}
                    <span className="finding-content">
                      <b>
                        {c.label} · {s}
                      </b>
                      {s === "failed" ? (
                        <FindingDetail detail={c.detail} />
                      ) : (
                        <span>{c.detail}</span>
                      )}
                    </span>
                    <ChevronRight className="jump" aria-hidden="true" />
                  </button>
                ));
                return s === "passed" ? (
                  <details key={s} className="passed-list">
                    <summary>
                      <CheckCircle2 size={18} />
                      {checks.length} {checks.length === 1 ? "check" : "checks"}{" "}
                      passed <ChevronDown size={17} />
                    </summary>
                    {rows}
                  </details>
                ) : (
                  <div className="check-group" key={s}>
                    <span className="check-count">
                      {checks.length}{" "}
                      {s === "failed"
                        ? checks.length === 1
                          ? "failed check"
                          : "failed checks"
                        : "to review"}
                    </span>
                    {rows}
                  </div>
                );
              })}
              {result.checks
                .filter((c) => c.candidate)
                .map((c) => (
                  <div key={c.candidate} className="decision">
                    <small>Document {c.candidate?.slice(0, 8)}</small>
                    <div className="actions">
                      <button
                        disabled={busy}
                        onClick={() => decide(c, "duplicate")}
                      >
                        Confirm duplicate
                      </button>
                      {!c.label.startsWith("Exact") && (
                        <button
                          disabled={busy}
                          onClick={() => decide(c, "distinct")}
                        >
                          Mark distinct
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              <p>
                Check differences against the page before posting. GST
                registration is unverified.
              </p>
              <div className="audit-action">
                <button disabled={busy} onClick={() => download("zip")}>
                  <Download size={16} />
                  Download evidence ZIP
                </button>
                <small>
                  Includes the original, checks, edits, evidence maps, review
                  letter and checksums. Keep it private.
                </small>
              </div>
              <div className="row">
                <select
                  aria-label="Report format"
                  value={format}
                  onChange={(e) => setFormat(e.target.value)}
                >
                  <option value="pdf">PDF</option>
                  <option value="csv">CSV</option>
                  <option value="json">JSON</option>
                </select>
                <button
                  className="primary"
                  onClick={() => download()}
                  disabled={busy}
                >
                  <Download size={16} />
                  Export report
                </button>
              </div>
            </section>
          )}
          {doc.kind === "invoice" && (
            <details className="panel hsn">
              <summary>
                <Settings2 size={18} />
                Optional GST checks
                <small>
                  {modeChanged
                    ? "Revalidate"
                    : hsnMode !== "off" || gstinChecksum
                      ? "Enabled"
                      : "Off"}
                </small>
                <ChevronDown size={17} />
              </summary>
              <p id="hsn-help">
                Optional for taxable goods sold to a registered buyer. Use the
                supplier’s aggregate turnover for the preceding financial year.
              </p>
              <label>
                Supplier turnover for HSN digit check
                <select
                  disabled={busy}
                  value={hsnMode}
                  aria-describedby="hsn-help"
                  onChange={(e) => setHsnMode(e.target.value as HsnMode)}
                >
                  <option value="off">Off</option>
                  <option value="unknown">Unknown</option>
                  <option value="upTo5Cr">Up to ₹5 crore</option>
                  <option value="over5Cr">Above ₹5 crore</option>
                </select>
              </label>
              {hsnMode !== "off" && (
                <small>
                  Notification 78/2020 · General digit count only. Excludes
                  services and special goods. No classification lookup.
                </small>
              )}
              <label>
                GSTIN checksum
                <select
                  disabled={busy}
                  value={gstinChecksum ? "on" : "off"}
                  aria-describedby="checksum-help"
                  onChange={(event) =>
                    setGstinChecksum(event.target.value === "on")
                  }
                >
                  <option value="off">Off</option>
                  <option value="on">Check supplier and buyer</option>
                </select>
              </label>
              <small id="checksum-help">
                For ordinary B2B GSTINs. This offline check cannot confirm
                registration.
              </small>
              {modeChanged && (
                <p role="status">
                  Validate to apply this selection to the report.
                </p>
              )}
            </details>
          )}
          {doc.kind === "invoice" &&
            !dirty &&
            (items ? (
              <Compare doc={doc} items={items} />
            ) : (
              <p role="alert">
                Return to the workspace and refresh the document list to compare
                orders.
              </p>
            ))}
          <section className="panel fields" id="fields" tabIndex={-1}>
            <h2>
              <FileSearch size={18} /> Review fields
            </h2>
            <p>
              Focus a field to locate its source. Use synthetic values only.
            </p>
            <div
              className="field-jump"
              role="group"
              aria-label="Jump to fields"
            >
              {Object.entries(groups).map(([group, keys]) => (
                <button
                  type="button"
                  key={group}
                  disabled={busy}
                  aria-current={keys.includes(focus) ? "location" : undefined}
                  onClick={() => document.getElementById(keys[0])?.focus()}
                >
                  {group}
                </button>
              ))}
            </div>
            {Object.entries(groups).map(([group, keys]) => (
              <fieldset key={group} disabled={busy}>
                <legend>{group}</legend>
                {keys.map((key) => (
                  <label key={key} data-selected={focus === key}>
                    <span>{fields[key].chargeLabel ?? fieldLabel(key)}</span>
                    <input
                      id={key}
                      className={key in changes ? "edited" : ""}
                      maxLength={100}
                      placeholder="Missing"
                      onFocus={() => {
                        select(key);
                        setPage(fields[key].page ?? page);
                      }}
                      value={
                        changes[key] ??
                        fields[key].corrected ??
                        fields[key].raw ??
                        ""
                      }
                      onChange={(e) => {
                        const value = e.target.value;
                        edit((current) => {
                          const next = { ...current, [key]: value };
                          if (
                            value ===
                            (fields[key].corrected ?? fields[key].raw ?? "")
                          )
                            delete next[key];
                          return next;
                        });
                      }}
                    />
                    {(fields[key].corrected !== undefined ||
                      key in changes) && (
                      <small>Original · {fields[key].raw ?? "Missing"}</small>
                    )}
                  </label>
                ))}
                {group === "Items" && (
                  <div className="actions">
                    <button
                      type="button"
                      disabled={lineCount + additionalLines >= 100}
                      onClick={addItem}
                    >
                      Add item
                    </button>
                    {additionalLines > 0 && (
                      <button type="button" onClick={undoItem}>
                        Undo last new item
                      </button>
                    )}
                  </div>
                )}
              </fieldset>
            ))}
            <button className="primary" onClick={validate} disabled={busy}>
              {receipt
                ? "Save receipt"
                : doc.kind === "po"
                  ? "Save order"
                  : "Save & validate"}
            </button>
          </section>
          <details
            className="panel"
            ref={exportsPanel}
            onToggle={(e) => {
              if (e.currentTarget.open) void execute(refreshExports);
            }}
          >
            <summary>
              <History size={17} /> Export history <ChevronDown size={17} />
            </summary>
            {history === undefined && (
              <p role="status">Loading export history…</p>
            )}
            {history === null && (
              <p role="alert">
                Could not load export history.{" "}
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void execute(refreshExports)}
                >
                  Retry history
                </button>
              </p>
            )}
            {history?.length === 0 && <p>No exports yet.</p>}
            {!!history?.length && (
              <p>
                History includes generated reports even if you cancelled the
                download.
              </p>
            )}
            {history?.map((h) => (
              <p key={h.created}>
                {h.format.toUpperCase()} ·{" "}
                {new Date(h.created).toLocaleString()}
              </p>
            ))}
          </details>
        </div>
      </div>
    </>
  );
}
