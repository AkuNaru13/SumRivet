import { memo, useState } from "react";
import {
  ArrowRight,
  Bookmark,
  CircleCheck,
  CircleAlert,
  CircleX,
  Clock3,
  SearchX,
  SlidersHorizontal,
  FileText,
  ClipboardList,
  PackageCheck,
  Search,
  Trash2,
} from "lucide-react";
export interface Item {
  id: string;
  kind: string;
  number: string;
  supplier: string;
  total: string;
  status: string;
  revision: number;
  created: string;
}
export const statusIcons: Record<string, typeof CircleCheck> = {
  Validated: CircleCheck,
  "Needs review": CircleAlert,
  "Failed validation": CircleX,
  Saved: Bookmark,
  "Awaiting review": Clock3,
};
export const allStatuses = [
  "Awaiting review",
  "Needs review",
  "Failed validation",
  "Validated",
  "Saved",
];

function queueFor(item: Item) {
  if (item.kind !== "invoice") return "Saved";
  return item.status === "Saved" ? undefined : item.status;
}
export function summarizeDocuments(items: Item[]) {
  let invoices = 0,
    orders = 0;
  const counts = new Map<string, number>();
  for (const item of items) {
    if (item.kind === "invoice") invoices++;
    if (item.kind === "po") orders++;
    const status = queueFor(item);
    if (status) counts.set(status, (counts.get(status) ?? 0) + 1);
  }
  return {
    invoices,
    orders,
    receipts: items.length - invoices - orders,
    counts,
  };
}

const documentTypes: Record<string, string> = {
  "": "All types",
  invoice: "Invoices",
  po: "Purchase orders",
  grn: "Goods receipt notes",
};
const sortLabels: Record<string, string> = {
  newest: "Newest first",
  oldest: "Oldest first",
  priority: "Review priority",
  supplier: "Supplier A–Z",
};
export const defaultOptions = {
  kind: "",
  from: "",
  through: "",
  sort: "newest",
};
type Options = typeof defaultOptions;
const supplierOrder = new Intl.Collator("en-IN", {
  numeric: true,
  sensitivity: "base",
});
const priority = [
  "Failed validation",
  "Needs review",
  "Awaiting review",
  "Validated",
  "Saved",
];
function rank(item: Item) {
  const position = priority.indexOf(queueFor(item) ?? "");
  return position < 0 ? priority.length : position;
}

// Added dates use the same local calendar as the displayed timestamp.
function localDay(created: string) {
  const date = new Date(created);
  if (!Number.isFinite(date.getTime())) return "";
  return [
    date.getFullYear(),
    String(date.getMonth() + 1).padStart(2, "0"),
    String(date.getDate()).padStart(2, "0"),
  ].join("-");
}

export function matchingDocuments(
  items: Item[],
  query: string,
  status: string,
  options: Options,
) {
  const needle = query.trim().toLowerCase();
  const { kind, from, through, sort } = options;
  const matches = items.filter((item) => {
    if (kind && item.kind !== kind) return false;
    if (status && queueFor(item) !== status) return false;
    if (
      needle &&
      !(item.number + " " + item.supplier).toLowerCase().includes(needle)
    )
      return false;
    if (!from && !through) return true;
    const day = localDay(item.created);
    return !!day && (!from || day >= from) && (!through || day <= through);
  });
  // The API supplies newest first. Stable sorts keep that order within ties.
  if (sort === "oldest") matches.reverse();
  if (sort === "priority") matches.sort((a, b) => rank(a) - rank(b));
  if (sort === "supplier")
    matches.sort(
      (a, b) =>
        Number(!a.supplier) - Number(!b.supplier) ||
        supplierOrder.compare(a.supplier, b.supplier),
    );
  return matches;
}

const addedDate = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
});
type RowActions = {
  busy: boolean;
  show: (id: string) => Promise<void>;
  remove: (item: Item) => Promise<void>;
  fail: (message: string) => void;
};
export function DocumentHistory({
  items,
  visible,
  options,
  setOptions,
  view,
  busy,
  query,
  search,
  filter,
  setFilter,
  show,
  remove,
  fail,
  navigate,
}: RowActions & {
  items: Item[];
  visible: Item[];
  options: Options;
  setOptions: (value: Options) => void;
  view: string;
  query: string;
  search: (q: string) => void;
  filter: string;
  setFilter: (s: string) => void;
  navigate: (view: string) => void;
}) {
  const full = view === "Documents";
  const active = !!(
    options.kind ||
    options.from ||
    options.through ||
    options.sort !== "newest"
  );
  const invalidRange = !!options.through && options.from > options.through;
  const [expanded, toggle] = useState(active);
  function reset() {
    setFilter("");
    search("");
    setOptions(defaultOptions);
  }
  const displayed = view !== "Documents" ? visible.slice(0, 5) : visible;
  return (
    <section className="history" aria-label="Document list">
      <div className="row toolbar">
        <h2>
          {view !== "Documents" ? "Recent documents" : "Document history"}{" "}
          {items.length > 0 && (
            <span className="count" aria-live="polite">
              {displayed.length < visible.length
                ? displayed.length + " of "
                : ""}
              {visible.length}
            </span>
          )}
        </h2>
        {items.length > 0 && (
          <div className="actions">
            <div className="search">
              <Search size={17} />
              <input
                type="search"
                aria-label="Search documents"
                placeholder="Supplier or number"
                value={query}
                onChange={(e) => search(e.target.value)}
              />
            </div>
            <select
              aria-label="Status"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              {["", ...allStatuses].map((s) => (
                <option value={s} key={s}>
                  {s || "All statuses"}
                </option>
              ))}
            </select>
            {full && (
              <button
                className="refine"
                aria-expanded={expanded}
                aria-controls="ledger-options"
                onClick={() => toggle(!expanded)}
              >
                <SlidersHorizontal size={16} />
                Filter &amp; sort
              </button>
            )}
          </div>
        )}
      </div>
      {full && items.length > 0 && (
        <div id="ledger-options" hidden={!expanded} className="ledger-options">
          <label>
            Document type
            <select
              value={options.kind}
              onChange={(e) => setOptions({ ...options, kind: e.target.value })}
            >
              {Object.entries(documentTypes).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Added from
            <input
              type="date"
              value={options.from}
              onChange={(e) => setOptions({ ...options, from: e.target.value })}
            />
          </label>
          <label>
            Added through
            <input
              type="date"
              value={options.through}
              aria-invalid={invalidRange}
              onChange={(e) =>
                setOptions({ ...options, through: e.target.value })
              }
            />
          </label>
          <label>
            Sort by
            <select
              value={options.sort}
              onChange={(e) => setOptions({ ...options, sort: e.target.value })}
            >
              {Object.entries(sortLabels).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <div className="row">
            <p>
              {options.sort === "priority"
                ? "Failed invoices first, then needs review, awaiting review, validated and saved."
                : "Added dates include both days and use this PC’s local time."}
            </p>
          </div>
        </div>
      )}
      {full && items.length > 0 && (
        <div className="queue-actions row">
          <p>
            {active && !expanded
              ? [
                  options.kind && documentTypes[options.kind],
                  options.from && "From " + options.from,
                  options.through && "Through " + options.through,
                  options.sort !== "newest" && sortLabels[options.sort],
                ]
                  .filter(Boolean)
                  .join(" · ")
              : visible.length
                ? "Review in the order shown below."
                : "No documents to review."}
          </p>
          <button
            className="plain"
            disabled={!active && !query && !filter}
            onClick={reset}
          >
            Reset all
          </button>
          <button
            className="primary"
            disabled={busy || !visible.length}
            onClick={() => show(visible[0].id).catch((e) => fail(e.message))}
          >
            Start review <ArrowRight size={16} />
          </button>
        </div>
      )}
      {invalidRange ? (
        <p role="alert">Choose an end date on or after the start date.</p>
      ) : (
        !visible.length && (
          <div className="empty">
            {items.length ? (
              <SearchX aria-hidden="true" size={32} />
            ) : (
              <FileText size={30} aria-hidden="true" />
            )}
            <h2>
              {items.length ? "No matching documents" : "No documents yet"}
            </h2>
            <p>
              {items.length
                ? "Try a different search or clear the filters."
                : "Your invoices, purchase orders and receipts will appear here."}
            </p>
            {items.length > 0 && <button onClick={reset}>Clear filters</button>}
          </div>
        )
      )}
      {visible.length > 0 && (
        <div className="record columns" aria-hidden="true">
          <span>Document</span>
          <span>Amount</span>
          <span className="date">Added</span>
          <span>Status</span>
        </div>
      )}
      {displayed.map((item) => (
        <DocumentRow
          key={item.id}
          item={item}
          busy={busy}
          show={show}
          remove={remove}
          fail={fail}
        />
      ))}
      {visible.length > displayed.length && (
        <button
          className="plain more"
          onClick={() => {
            navigate("Documents");
            window.scrollTo(0, 0);
          }}
        >
          View all {visible.length} documents <ArrowRight size={16} />
        </button>
      )}
    </section>
  );
}

const DocumentRow = memo(function DocumentRow({
  item: i,
  busy,
  show,
  remove,
  fail,
}: RowActions & { item: Item }) {
  const Icon = statusIcons[i.status] ?? Clock3;
  const created = new Date(i.created);
  const DocumentIcon =
    i.kind === "grn"
      ? PackageCheck
      : i.kind === "po"
        ? ClipboardList
        : FileText;
  return (
    <div className="record">
      <button
        className="plain"
        disabled={busy}
        onClick={() => show(i.id).catch((e) => fail(e.message))}
      >
        <DocumentIcon size={20} />
        <span>
          {i.supplier || "Unknown supplier"}
          <small>
            {i.kind === "grn" ? "GRN" : i.kind === "po" ? "PO" : "Invoice"} ·{" "}
            {i.number || "No number"}
          </small>
        </span>
      </button>
      <span className="amount">{i.total || "—"}</span>
      <span className="date">
        {Number.isNaN(created.getTime()) ? "—" : addedDate.format(created)}
      </span>
      <small className={"badge " + i.status.split(" ")[0].toLowerCase()}>
        <Icon size={15} />
        {i.status}
      </small>
      <button
        className="remove"
        disabled={busy}
        aria-label={
          "Delete document " + (i.number || i.supplier || i.id.slice(0, 8))
        }
        onClick={() => remove(i).catch((e) => fail(e.message))}
      >
        <Trash2 size={17} />
      </button>
    </div>
  );
});
