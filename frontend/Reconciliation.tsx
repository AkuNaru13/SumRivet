import { saveDownload } from "./downloads";
import { useMemo, useState, useRef, useEffect } from "react";
import {
  Download,
  ArrowRight,
  ChevronRight,
  Plus,
  FileSpreadsheet,
  CircleHelp,
} from "lucide-react";
import {
  GstHistory,
  type HistoryIndex,
  type SavedComparison,
} from "./GstHistory";
import { GstExecutive } from "./GstExecutive";
import { GstWorkflow } from "./GstWorkflow";
import { GstEvidence } from "./GstEvidence";
import { downloadCsv } from "./gstCsv";
import type { Result } from "./gstData";
import { request } from "./api";

function Findings({
  result,
  exportFile,
  save,
  busy,
}: {
  result: Result;
  exportFile: () => void;
  save?: () => void;
  busy: boolean;
}) {
  const [filter, setFilter] = useState("All");
  const [page, setPage] = useState(0);
  const [query, search] = useState("");
  const rows = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (filter === "All" && !term) return result.rows;
    return result.rows.filter(
      (row) =>
        (filter === "To review"
          ? row.status !== "Exact" && row.status !== "Within tolerance"
          : filter === "All" || row.status === filter) &&
        [row.book, row.portal].some(
          (e) =>
            e &&
            [e.number, e.supplier, e.original].some((t) =>
              t.toLowerCase().includes(term),
            ),
        ),
    );
  }, [result.rows, query, filter]);
  const start = page * 25;
  const exact = result.counts.Exact ?? 0;
  const within = result.counts["Within tolerance"] ?? 0;
  const reviewCount = result.rows.length - exact - within;
  return (
    <section
      className="panel gst-report"
      tabIndex={-1}
      aria-label="Reconciliation results"
    >
      <div className="gst-bar">
        <div>
          <h2>
            {result.form} · {result.period.slice(0, 2)}/{result.period.slice(2)}
          </h2>
          <p>
            {result.recipient} · {result.registerCount} in register ·{" "}
            {result.statementCount} in statement
          </p>
        </div>
        <div className="gst-actions">
          {save && (
            <button disabled={busy} onClick={save}>
              Save to history
            </button>
          )}
          <button className="primary" disabled={busy} onClick={exportFile}>
            <FileSpreadsheet size={16} />
            Export Excel
          </button>
          <button onClick={() => downloadCsv(result)}>
            <Download size={16} />
            Export full CSV
          </button>
        </div>
      </div>
      <div
        className="gst-totals"
        role="group"
        aria-label="Filter by match outcome"
      >
        {Object.entries({
          "To review": reviewCount,
          Exact: exact,
          "Within tolerance": within,
        }).map(([label, count]) => (
          <button
            key={label}
            type="button"
            aria-pressed={filter === label}
            disabled={!count}
            onClick={() => {
              setPage(0);
              setFilter(filter === label ? "All" : label);
            }}
          >
            <b>{count}</b>
            {label}
          </button>
        ))}
      </div>
      <p>
        Review only. Missing entries do not establish filing status. No credit
        eligibility decision. Exports contain both sources. Keep them private.
      </p>
      {result.excluded.length > 0 && (
        <p className="review">
          Excluded sections · {result.excluded.join(", ")}
        </p>
      )}
      <div className="gst-bar gst-filters">
        <label>
          Show results
          <select
            value={filter}
            onChange={(e) => {
              setPage(0);
              setFilter(e.target.value);
            }}
          >
            <option value="All">All ({result.rows.length})</option>
            <option value="To review">To review ({reviewCount})</option>
            {Object.entries(result.counts).map(([name, count]) => (
              <option value={name} key={name}>
                {name} ({count})
              </option>
            ))}
          </select>
        </label>
        <label>
          Find invoice or supplier
          <input
            type="search"
            value={query}
            onChange={(e) => {
              setPage(0);
              search(e.target.value);
            }}
            placeholder="Invoice number or GSTIN"
          />
        </label>
      </div>
      <p role="status">
        {rows.length === 1
          ? "1 result."
          : rows.length
            ? `Showing ${start + 1}–${Math.min(start + 25, rows.length)} of ${rows.length} results.`
            : "No results for this filter."}{" "}
        Differences in INR use register minus statement. Expand a row for tax
        details.
      </p>
      {rows.slice(start, start + 25).map((r) => {
        const primary = r.book ?? r.portal!;
        return (
          <details
            key={[r.book?.source, r.portal?.source].join("/")}
            className="gst-item"
            data-result={r.status}
          >
            <summary>
              <ChevronRight size={16} aria-hidden="true" />
              <span>
                <strong>{primary.number}</strong>{" "}
                <span className="gst-supplier">{primary.supplier}</span>
                <small>{r.reason}</small>
              </span>
              <b>{r.status}</b>
            </summary>
            <GstEvidence r={r} form={result.form} />
          </details>
        );
      })}
      {rows.length > 25 && (
        <div className="gst-bar">
          <button disabled={!page} onClick={() => setPage(page - 1)}>
            Previous
          </button>
          <span>
            {start + 1}–{Math.min(start + 25, rows.length)} of {rows.length}
          </span>
          <button
            disabled={start + 25 >= rows.length}
            onClick={() => setPage(page + 1)}
          >
            Next
          </button>
        </div>
      )}
    </section>
  );
}

function excel(file: File) {
  return file.name.toLowerCase().endsWith(".xlsx");
}
async function read(file: File, mb: number) {
  if (excel(file)) mb = 8;
  if (!file.size || file.size > mb * 1024 * 1024)
    throw Error("Choose a non-empty file within the displayed size limit.");
  if (excel(file))
    return new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(",")[1]);
      reader.onerror = () => reject(Error("Unable to read Excel file."));
      reader.readAsDataURL(file);
    });
  const bytes = await file.arrayBuffer();
  try {
    return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(
      bytes,
    );
  } catch {
    throw Error("Save the register and statement as UTF-8 text first.");
  }
}

type Job = {
  form: string;
  statement: File;
  register: File;
  portal: boolean;
  portalRecipient: string;
  portalPeriod: string;
  valueTolerance: string;
  taxTolerance: string;
};
type Summary = { job: Job; result?: Omit<Result, "rows">; error?: string };
async function compare(
  job: Job,
  exportExcel = false,
  expectedHashes?: string[],
  saveHistory = false,
) {
  const { register, statement, portal, ...settings } = job;
  if (portal && !excel(statement))
    throw Error("Select an XLSX portal workbook.");
  return request("/reconcile", "POST", {
    ...settings,
    exportExcel,
    expectedHashes,
    saveHistory,
    registerFormat: excel(register) ? "xlsx" : "csv",
    statementFormat: portal ? "portal" : excel(statement) ? "xlsx" : "json",
    register: await read(register, 8),
    statement: await read(statement, 16),
  });
}
function Pair({ index, remove }: { index: number; remove?: () => void }) {
  const [portal, setPortal] = useState(false);
  const suffix = index ? String(index) : "";
  return (
    <div className="gst-pair" role="group" aria-label={"Pair " + (index + 1)}>
      <div className="gst-bar">
        <strong>Pair {index + 1}</strong>
        <label>
          <input
            type="checkbox"
            name={"portal" + suffix}
            checked={portal}
            onChange={(e) => setPortal(e.target.checked)}
          />{" "}
          GST portal workbook
        </label>
        {remove && (
          <button type="button" className="plain" onClick={remove}>
            Remove pair
          </button>
        )}
      </div>
      <div className="gst-grid">
        <label>
          Statement type
          <select name={"form" + suffix}>
            <option>GSTR-2B</option>
            <option>GSTR-2A</option>
          </select>
        </label>
        <label>
          <span>
            Statement <small>{portal ? "Portal XLSX" : "JSON or XLSX"}</small>
          </span>
          <input
            key={String(portal)}
            type="file"
            name={"statement" + suffix}
            required
            accept={portal ? ".xlsx" : ".json,.xlsx"}
          />
        </label>
        <label>
          <span>
            Purchase register <small>CSV or XLSX</small>
          </span>
          <input
            type="file"
            name={"register" + suffix}
            required
            accept=".csv,.xlsx"
          />
        </label>
      </div>
      {portal && (
        <div className="gst-grid">
          <label>
            Recipient GSTIN
            <input
              name={"recipient" + suffix}
              required
              maxLength={15}
              minLength={15}
            />
          </label>
          <label>
            Statement period (MMYYYY)
            <input
              name={"period" + suffix}
              required
              inputMode="numeric"
              pattern="(0[1-9]|1[0-2])20[0-9]{2}"
            />
          </label>
          <span>
            Confirm both from the portal. Only B2B and B2BA are compared. Check
            excluded sheets and flags.
          </span>
        </div>
      )}
    </div>
  );
}
export function Reconciliation({
  busy,
  working,
}: {
  busy: boolean;
  working: (v: boolean) => void;
}) {
  const [pairs, setPairs] = useState([0]);
  const [resetKey, setResetKey] = useState(0);
  const [summaries, setSummaries] = useState<Summary[]>([]);
  const [active, setActive] = useState<Job>();
  const [progress, setProgress] = useState("");
  const [value, setValue] = useState("0.00"),
    [tax, setTax] = useState("0.00");
  const [result, setResult] = useState<Result>();
  const [error, fail] = useState("");
  const errorMessage = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (error) errorMessage.current?.scrollIntoView({ block: "nearest" });
  }, [error]);
  const comparison = useRef<HTMLDivElement>(null);
  const reveal = useRef<"batch" | "report" | null>(null);
  useEffect(() => {
    if (!reveal.current || busy) return;
    const target = comparison.current?.querySelector<HTMLElement>(
      reveal.current === "batch" ? ".gst-report" : ".gst-report:last-child",
    );
    reveal.current = null;
    target?.focus({ preventScroll: true });
    target?.scrollIntoView({ block: "start" });
  }, [busy, result, summaries]);
  const [workflow, setWorkflow] = useState<string>();
  const [history, setHistory] = useState<HistoryIndex>();
  const [detail, setDetail] = useState<SavedComparison>();
  const [notice, setNotice] = useState("");
  const retained = sessionStorage.historyMode === "true";
  const base = "/reconcile/history";

  async function historyAction(task: () => Promise<void>) {
    working(true);
    fail("");
    setNotice("");
    try {
      await task();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      working(false);
    }
  }

  async function showHistory(id?: string, notice = "") {
    const index: HistoryIndex = await (await request(base)).json();
    const selected = id ?? index.items[0]?.id;
    setHistory(index);
    setDetail(undefined);
    setNotice(notice);
    if (selected) await selectSnapshot(selected);
  }
  async function selectSnapshot(id: string) {
    const snapshot: SavedComparison = await (
      await request(base + "/" + id)
    ).json();
    setDetail(snapshot);
  }
  async function save() {
    if (!active || !result) return;
    const snapshot = await (
      await compare(
        active,
        false,
        [result.registerHash, result.statementHash],
        true,
      )
    ).json();
    await showHistory(
      snapshot.id,
      retained
        ? "Saved in this encrypted workspace."
        : "Saved for this session.",
    );
  }
  async function restore(file: File) {
    if (file.size > 40 * 1024 ** 2)
      throw Error("Choose an archive up to 40 MiB.");
    const snapshot = await (
      await request(base + "/import", "POST", file, {
        "Content-Type": "application/octet-stream",
      })
    ).json();
    await showHistory(
      snapshot.id,
      snapshot.added
        ? "Archive imported."
        : "This archive is already in history.",
    );
  }
  async function downloadSaved(
    type: "excel" | "archive" | "supplier",
    supplier?: string,
  ) {
    if (!detail) return;
    const response = await request(
      base +
        "/" +
        detail.id +
        "?" +
        type +
        "=" +
        encodeURIComponent(supplier ?? "true"),
    );
    await saveDownload(
      response.headers
        .get("Content-Disposition")
        ?.match(/filename="([^"]+)"/)?.[1] ?? "SumRivet.xlsx",
      await response.blob(),
      type === "archive" ? "archive" : "private",
    );
  }

  function clear() {
    setNotice("");
    setResult(undefined);
    setActive(undefined);
    setSummaries([]);
    fail("");
  }
  async function run(files: FormData) {
    clear();
    const jobs = pairs.map((index) => {
      const suffix = index ? String(index) : "";
      return {
        form: String(files.get("form" + suffix)),
        register: files.get("register" + suffix) as File,
        statement: files.get("statement" + suffix) as File,
        portal: files.has("portal" + suffix),
        portalRecipient: String(files.get("recipient" + suffix) ?? ""),
        portalPeriod: String(files.get("period" + suffix) ?? ""),
        valueTolerance: value,
        taxTolerance: tax,
      };
    });
    if (
      ![value, tax].every((t) =>
        /^(?:[0-9]{1,2}(?:\.[0-9]{1,2})?|100(?:\.00?)?)$/.test(t),
      )
    ) {
      fail("Enter limits between 0 and 100 with up to two decimals.");
      return;
    }
    working(true);
    const done: Summary[] = [];
    try {
      for (const [i, job] of jobs.entries()) {
        setProgress("Comparing " + (i + 1) + " of " + jobs.length);
        try {
          const data: Result = await (await compare(job)).json();
          const { rows, ...summary } = data;
          if (!done.some((item) => item.result)) {
            setResult({ ...summary, rows });
            setActive(job);
          }
          done.push({ job, result: summary });
        } catch (e) {
          const message = (e as Error).message;
          done.push({ job, error: message });
          if (jobs.length === 1) fail(message);
        }
        if (
          done.length === jobs.length &&
          (jobs.length > 1 || done[0].result)
        ) {
          reveal.current = jobs.length > 1 ? "batch" : "report";
        }
        setSummaries([...done]);
      }
    } finally {
      working(false);
      setProgress("");
    }
  }
  async function open(job: Job, download = false) {
    working(true);
    fail("");
    setProgress(download ? "Preparing Excel report" : "Opening comparison");
    try {
      const response = await compare(
        job,
        download,
        download && result
          ? [result.registerHash, result.statementHash]
          : undefined,
      );
      if (download) {
        await saveDownload(
          "SumRivet-" +
            job.form +
            "-" +
            result?.period +
            "-" +
            result?.recipient +
            ".xlsx",
          await response.blob(),
        );
      } else {
        const data: Result = await response.json();
        const saved = summaries.find((item) => item.job === job)?.result;
        if (
          saved?.registerHash !== data.registerHash ||
          saved.statementHash !== data.statementHash
        )
          throw Error("Inputs changed. Reconcile the batch again.");
        setActive(job);
        reveal.current = "report";
        setResult(data);
      }
    } catch (e) {
      fail((e as Error).message);
    } finally {
      working(false);
      setProgress("");
    }
  }
  return (
    <div className="gst-view">
      <div
        className="gst-actions gst-sections"
        role="group"
        aria-label="Reconciliation views"
      >
        <button
          aria-pressed={!history && workflow === undefined}
          disabled={busy}
          onClick={() => {
            setWorkflow(undefined);
            setHistory(undefined);
            setDetail(undefined);
            fail("");
            setNotice("");
          }}
        >
          Compare files
        </button>
        <button
          aria-pressed={!!history && workflow === undefined}
          disabled={busy}
          onClick={() => {
            setWorkflow(undefined);
            void historyAction(() => showHistory(detail?.id));
          }}
        >
          GST history
        </button>
        <button
          disabled={busy}
          aria-pressed={workflow !== undefined && workflow !== "executive"}
          onClick={() => setWorkflow("")}
        >
          Resolutions
        </button>
        <button
          disabled={busy}
          aria-pressed={workflow === "executive"}
          onClick={() => setWorkflow("executive")}
        >
          Executive
        </button>
      </div>
      {workflow === "executive" ? (
        <GstExecutive busy={busy} working={working} />
      ) : (
        workflow !== undefined && (
          <GstWorkflow
            key={workflow}
            busy={busy}
            working={working}
            initial={workflow}
          />
        )
      )}
      {workflow === undefined && notice && <p role="status">{notice}</p>}
      {workflow === undefined && history && (
        <>
          <GstHistory
            key={"history-" + detail?.id}
            busy={busy}
            resolve={setWorkflow}
            index={history}
            detail={detail}
            select={(id) => void historyAction(() => selectSnapshot(id))}
            restore={(file) => void historyAction(() => restore(file))}
            download={(type, supplier) =>
              void historyAction(() => downloadSaved(type, supplier))
            }
          />
          {error && (
            <p ref={errorMessage} role="alert" className="error">
              {error}
            </p>
          )}
          {detail && (
            <Findings
              key={detail.id}
              result={detail.result}
              busy={busy}
              exportFile={() =>
                void historyAction(() => downloadSaved("excel"))
              }
            />
          )}
        </>
      )}
      <div ref={comparison} hidden={!!history || workflow !== undefined}>
        <div className="gst-view">
          <form
            className="panel gst-import"
            onSubmit={(e) => {
              e.preventDefault();
              void run(new FormData(e.currentTarget));
            }}
            onChange={clear}
            onReset={() => {
              clear();
              setPairs([0]);
              setResetKey((key) => key + 1);
              setValue("0.00");
              setTax("0.00");
            }}
          >
            <fieldset disabled={busy}>
              <div className="gst-bar gst-title">
                <h2>Import B2B invoices</h2>
                <div className="gst-templates">
                  <button
                    type="button"
                    className="plain"
                    onClick={() => downloadCsv()}
                  >
                    <Download size={15} />
                    CSV template
                  </button>
                  <a href="/api/v1/reconcile/template/register" download>
                    <Download size={15} />
                    Register XLSX
                  </a>
                  <a href="/api/v1/reconcile/template/statement" download>
                    <Download size={15} />
                    Statement XLSX
                  </a>
                </div>
              </div>
              <p>
                Use synthetic files for the same recipient and period. Leaving
                GST clears unsaved results.{" "}
                {retained
                  ? "Saved results and evidence stay encrypted in this workspace."
                  : "Saved results last until this session ends."}{" "}
                Source files stay out of history.
              </p>
              <details className="gst-help">
                <summary>
                  <CircleHelp size={16} /> File formats and limits{" "}
                  <ChevronRight size={15} />
                </summary>
                <p>
                  Run up to ten pairs in sequence, with up to 25,000 invoices
                  per file. JSON files can be up to 16 MiB. CSV and XLSX files
                  can be up to 8 MiB each.
                </p>
                <p>
                  Use MMYYYY for the period and DD-MM-YYYY for invoice dates.
                  Enter zero explicitly where applicable. Blank amounts require
                  review.
                </p>
                <p>
                  For Excel templates, use one sheet, plain values and text
                  invoice numbers. Include B2B or B2BA, the original number for
                  amendments and review_flag Y for flagged or uncertain entries,
                  N otherwise.
                </p>
              </details>
              {pairs.map((id, index) => (
                <Pair
                  key={resetKey + "-" + id}
                  index={index}
                  remove={
                    index
                      ? () => {
                          clear();
                          setPairs(pairs.filter((n) => n !== id));
                        }
                      : undefined
                  }
                />
              ))}
              <div className="gst-add">
                {pairs.length < 10 && (
                  <button
                    type="button"
                    onClick={() => {
                      clear();
                      setPairs([...pairs, Math.max(...pairs) + 1]);
                    }}
                  >
                    <Plus size={16} />
                    Add pair
                  </button>
                )}
                <small>
                  {pairs.length} of 10 pairs · JSON up to 16 MiB · CSV or XLSX
                  up to 8 MiB
                </small>
              </div>
              <div
                className="gst-grid gst-limits"
                role="group"
                aria-label="Matching tolerances"
              >
                <label>
                  Value tolerance (INR)
                  <input
                    inputMode="decimal"
                    value={value}
                    onChange={(e) => setValue(e.target.value)}
                  />
                </label>
                <label>
                  Tax tolerance (INR)
                  <input
                    inputMode="decimal"
                    value={tax}
                    onChange={(e) => setTax(e.target.value)}
                  />
                </label>
                <div className="gst-actions gst-submit">
                  <button className="primary" type="submit">
                    {busy ? progress || "Reconciling…" : "Reconcile"}{" "}
                    <ArrowRight size={16} />
                  </button>
                  <button type="reset">Clear files</button>
                </div>
                <span>
                  0–100 inclusive. Value applies to invoice and taxable amounts.
                  Tax applies to each component.
                </span>
              </div>
              {error && (
                <p ref={errorMessage} role="alert" className="error">
                  {error}
                </p>
              )}
            </fieldset>
          </form>
          {pairs.length > 1 && summaries.length > 0 && (
            <section
              className="panel gst-report"
              tabIndex={-1}
              aria-label="Batch results"
            >
              <h2>
                Batch results · {summaries.length} of {pairs.length}
              </h2>
              {summaries.map(({ job, result: r, error }, i) => (
                <div
                  key={i}
                  className="gst-bar gst-batch-row"
                  data-selected={active === job}
                >
                  <div>
                    <strong>
                      {i + 1} · {job.statement.name} / {job.register.name}
                    </strong>
                    {r ? (
                      <p>
                        {r.form} · {r.recipient} · {r.period} ·{" "}
                        {Object.entries(r.counts)
                          .map(([status, count]) => status + " " + count)
                          .join(" · ")}
                      </p>
                    ) : (
                      <p role="alert" className="error">
                        {error}
                      </p>
                    )}
                  </div>
                  {r && (
                    <button
                      disabled={busy || active === job}
                      onClick={() => void open(job)}
                    >
                      {active === job ? "Selected" : "View results"}
                    </button>
                  )}
                </div>
              ))}
            </section>
          )}
          {result && active && (
            <Findings
              key={result.statementHash + result.registerHash}
              result={result}
              busy={busy}
              save={() => void historyAction(save)}
              exportFile={() => void open(active, true)}
            />
          )}
        </div>
      </div>
    </div>
  );
}
