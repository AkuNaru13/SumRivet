import { Operations } from "./Operations";
import { Reconciliation } from "./Reconciliation";
import { Policies } from "./Policies";
import {
  Fragment,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  LayoutDashboard,
  Inbox,
  BookOpen,
  UserRound,
  Files,
  Settings2,
  LockKeyhole,
  LogOut,
  FileSpreadsheet,
  CalendarDays,
  Upload,
} from "lucide-react";
import { Appearance } from "./Appearance";
import { Dashboard, Overview } from "./Overview";
import { Vendors } from "./Vendors";
import { ToggleGroup } from "./ToggleGroup";
import { Legal } from "./Legal";
import { Brand } from "./Brand";
import { request } from "./api";
import { Review, type Doc } from "./Review";
import { UploadPanel } from "./UploadPanel";
import {
  DocumentHistory,
  type Item,
  allStatuses,
  statusIcons,
  summarizeDocuments,
  matchingDocuments,
  defaultOptions,
} from "./DocumentHistory";
const dayFormat = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "long",
  year: "numeric",
});
export function Workspace({
  saved,
  close,
  preview,
}: {
  saved: boolean;
  close: () => Promise<void>;
  preview: () => void;
}) {
  const [options, setOptions] = useState(defaultOptions);
  const [vendors, setVendors] = useState(false);
  const [view, navigate] = useState("Workspace");
  const [kind, type] = useState("invoice");
  const dialog = useRef<HTMLDialogElement>(null);
  const latest = useRef(0);
  const [historyError, setHistoryError] = useState("");
  const [items, list] = useState<Item[]>(),
    [doc, open] = useState<Doc>(),
    [query, search] = useState(""),
    [filter, setFilter] = useState("");
  const [error, fail] = useState(""),
    [processing, working] = useState(false);
  const [opening, setOpening] = useState(false);
  const busy = processing || opening;
  const [applied, setApplied] = useState<string>();
  const [tolerance, setTolerance] = useState(""),
    [notice, notify] = useState("");
  const [settingsError, setSettingsError] = useState("");
  const [policyDraft, setPolicyDraft] = useState(false);
  function loadSettings() {
    setSettingsError("");
    request("/settings")
      .then((r) => r.json())
      .then((s) => {
        setApplied(s.tolerance);
        setTolerance(s.tolerance);
      })
      .catch((e) => setSettingsError(e.message));
  }
  useEffect(loadSettings, []);
  async function saveSettings() {
    try {
      working(true);
      fail("");
      notify("");
      invalidateHistory();
      await request("/settings", "PUT", { tolerance });
      setApplied(tolerance);
      notify(
        "Tolerance saved. Validate retained invoices again before exporting.",
      );
    } catch (e) {
      fail((e as Error).message);
    } finally {
      await refresh();
      working(false);
    }
  }
  const invalidateHistory = useCallback(() => {
    latest.current++;
    list(undefined);
    setHistoryError("");
  }, []);
  const refresh = useCallback(async () => {
    invalidateHistory();
    const generation = latest.current;
    try {
      const next: Item[] = (await (await request("/documents")).json()).items;
      if (generation !== latest.current) return;
      list(next);
      if (!next.length) {
        search("");
        setFilter("");
        setOptions(defaultOptions);
      }
    } catch (e) {
      if (generation === latest.current) setHistoryError((e as Error).message);
    }
  }, [invalidateHistory]);
  useEffect(() => {
    void refresh();
  }, [refresh]);
  const main = useRef<HTMLElement>(null);
  useEffect(() => {
    main.current?.querySelector("h1")?.focus({ preventScroll: true });
  }, [view, doc?.id]);
  const show = useCallback(async (id: string) => {
    setOpening(true);
    fail("");
    try {
      open(await (await request("/documents/" + id)).json());
      window.scrollTo(0, 0);
    } finally {
      setOpening(false);
    }
  }, []);
  const [removing, setRemoving] = useState(false);
  const remove = useCallback(
    async (item: Item) => {
      if (
        !confirm(
          `Delete ${item.number || item.supplier || "this local document"} and its revisions? Existing downloads remain. Other reports will need revalidation.`,
        )
      )
        return;
      working(true);
      fail("");
      setRemoving(true);
      latest.current++;
      list(items?.filter((row) => row.id !== item.id));
      try {
        await request("/documents/" + item.id, "DELETE", undefined, {
          "If-Match": String(item.revision),
        });
        await refresh();
      } catch (e) {
        list(items);
        throw e;
      } finally {
        setRemoving(false);
        working(false);
      }
    },
    [items, refresh],
  );
  function leaveSettings() {
    if (policyDraft && !confirm("Discard the unsaved policy draft?"))
      return false;
    setPolicyDraft(false);
    return true;
  }
  function go(name: string, status = "") {
    if (view === "Settings" && name !== view && !leaveSettings()) return;
    setVendors(false);
    setFilter(status);
    setOptions(defaultOptions);
    search("");
    navigate(name);
    fail("");
    notify("");
    window.scrollTo(0, 0);
  }
  const visible = useMemo(
    () => (items ? matchingDocuments(items, query, filter, options) : []),
    [items, query, filter, options],
  );
  const summary = useMemo(() => items && summarizeDocuments(items), [items]);
  return (
    <div className={doc ? "reader" : "desk"}>
      <button
        className="skip-main"
        onClick={() => main.current?.querySelector("h1")?.focus()}
      >
        Skip to content
      </button>
      <header>
        <div className="bar">
          <Brand />
          {!doc && (
            <nav aria-label="Main">
              {(
                [
                  ["Workspace", Inbox],
                  ["Dashboard", LayoutDashboard],
                  ["Documents", Files],
                  ["GST", FileSpreadsheet],
                  ["Overview", BookOpen],
                  ["Settings", Settings2],
                ] as const
              ).map(([name, Icon]) => (
                <button
                  key={name}
                  disabled={busy}
                  aria-current={view === name ? "page" : undefined}
                  onClick={() => go(name)}
                >
                  <Icon size={17} />
                  {name}
                </button>
              ))}
              <div className="queues">
                <span className="queue-heading">Invoices</span>
                {allStatuses.map((status) => {
                  const Icon = statusIcons[status];
                  const count = summary
                    ? (summary.counts.get(status) ?? 0)
                    : undefined;
                  return (
                    <Fragment key={status}>
                      {status === "Saved" && (
                        <span className="queue-heading">
                          Orders and receipts
                        </span>
                      )}
                      <button
                        data-status={status}
                        disabled={
                          busy ||
                          count === undefined ||
                          (!count && filter !== status)
                        }
                        aria-pressed={filter === status}
                        onClick={() =>
                          go("Documents", filter === status ? "" : status)
                        }
                      >
                        <Icon size={16} />
                        {status}
                        <span>{count ?? "–"}</span>
                      </button>
                    </Fragment>
                  );
                })}
              </div>
            </nav>
          )}
          <Appearance />
          {!doc && (
            <button
              className="account-link"
              aria-label="Login and signup preview"
              title="Login and signup preview"
              disabled={busy}
              onClick={() => {
                if (leaveSettings()) preview();
              }}
            >
              <UserRound size={17} />
              <span>Account preview</span>
            </button>
          )}
          <span className="mode">
            <LockKeyhole size={15} />
            {saved ? "Local history" : "Session only"}
          </span>
          <button
            className="close"
            aria-label="Close session"
            onClick={() => dialog.current?.showModal()}
          >
            <LogOut size={17} />
            <span>Close session</span>
          </button>
        </div>
      </header>
      <dialog
        ref={dialog}
        aria-labelledby="close-title"
        aria-describedby="close-warning"
        onKeyDown={(e) => {
          if (e.key !== "Tab" || e.altKey || e.ctrlKey || e.metaKey) return;
          const actions =
            e.currentTarget.querySelectorAll<HTMLButtonElement>(
              "button:enabled",
            );
          const first = actions[0],
            last = actions[actions.length - 1];
          if (first && last && e.target === (e.shiftKey ? first : last)) {
            e.preventDefault();
            (e.shiftKey ? last : first).focus();
          }
        }}
      >
        <h2 id="close-title">Close this session?</h2>
        <p id="close-warning">
          {saved
            ? "Saved documents stay on this PC."
            : "All temporary documents will be lost."}{" "}
          Unsaved changes and unfinished uploads will be lost.
        </p>
        <div className="actions">
          <button onClick={() => dialog.current?.close()}>Keep working</button>
          <button
            className="danger"
            onClick={() =>
              close().catch((e) => {
                dialog.current?.close();
                fail(e.message);
              })
            }
          >
            Close session
          </button>
        </div>
      </dialog>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {opening && (
        <p role="status" className="opening-document">
          Opening document…
        </p>
      )}
      <main
        inert={opening}
        ref={main}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => e.preventDefault()}
        key={doc?.id ?? view}
        className={doc ? "review-page" : "workspace"}
      >
        {doc ? (
          <Review
            initial={doc}
            queue={view === "Documents" && !vendors ? visible : undefined}
            openDocument={show}
            items={items}
            back={() => {
              open(undefined);
              void refresh();
              window.scrollTo(0, 0);
            }}
          />
        ) : (
          <>
            <div className="utility">
              <span className="safe">
                <i />
                Local processing
              </span>
              <span>
                <CalendarDays size={15} />
                {dayFormat.format()}
              </span>
            </div>
            {view === "Overview" ? (
              <Overview label="Open workspace" action={() => go("Workspace")} />
            ) : (
              <>
                <div className="row heading">
                  <div>
                    <h1 tabIndex={-1}>
                      {view === "GST"
                        ? "GST reconciliation"
                        : view === "Workspace"
                          ? "Document workspace"
                          : view}
                    </h1>
                    <p>
                      {view === "Workspace"
                        ? "Check invoices and purchase orders before posting."
                        : view === "Dashboard"
                          ? "Status of the 50 most recent documents in this workspace."
                          : view === "GST"
                            ? "Compare purchase registers with GSTR-2A or GSTR-2B statements."
                            : view === "Settings"
                              ? "Manage validation rules and local storage."
                              : vendors
                                ? "Review supplier document quality across recent invoices."
                                : "Search the 50 most recent invoices, orders and receipts."}
                    </p>
                  </div>
                  {view === "Documents" || view === "Dashboard" ? (
                    <button className="primary" onClick={() => go("Workspace")}>
                      <Upload size={17} />
                      Add document
                    </button>
                  ) : null}
                </div>
                {Number(sessionStorage.interrupted) > 0 && (
                  <p role="alert">
                    Interrupted uploads · {sessionStorage.interrupted}. Upload
                    those files again.
                  </p>
                )}
                {historyError && (
                  <div role="alert" className="error-banner">
                    <span>Document history unavailable. {historyError}</span>
                    <button disabled={busy} onClick={refresh}>
                      Retry document list
                    </button>
                  </div>
                )}
                {view === "GST" ? (
                  <Reconciliation busy={busy} working={working} />
                ) : view === "Settings" ? (
                  <>
                    <section className="panel settings">
                      <div>
                        <h2>
                          <Settings2 size={19} />
                          Validation settings
                        </h2>
                        <p>
                          SumRivet checks printed totals and tax components.
                          Optional identifier checks cannot verify registration
                          or tax rates.
                        </p>
                        {settingsError && (
                          <div className="error-banner" role="alert">
                            <span>Settings unavailable. {settingsError}</span>
                            <button disabled={busy} onClick={loadSettings}>
                              Retry settings
                            </button>
                          </div>
                        )}
                        <label>
                          Rounding tolerance (₹0–1)
                          <input
                            value={tolerance}
                            disabled={busy || applied === undefined}
                            aria-describedby="applied"
                            inputMode="decimal"
                            onChange={(e) => {
                              notify("");
                              fail("");
                              setTolerance(e.target.value);
                            }}
                          />
                        </label>
                        <p id="applied">
                          {applied !== undefined && (
                            <>
                              Current tolerance ₹{applied}
                              {applied !== tolerance && " · Unsaved changes"}
                            </>
                          )}
                        </p>
                        <div className="actions">
                          <button
                            className="primary"
                            disabled={
                              busy ||
                              applied === undefined ||
                              applied === tolerance
                            }
                            onClick={saveSettings}
                          >
                            Apply tolerance
                          </button>
                          {applied !== undefined && applied !== tolerance && (
                            <button
                              disabled={busy}
                              onClick={() => {
                                setTolerance(applied);
                                fail("");
                              }}
                            >
                              Discard changes
                            </button>
                          )}
                        </div>
                        {notice && <p role="status">{notice}</p>}
                      </div>
                      <div>
                        <h2>
                          <LockKeyhole size={18} />
                          Privacy and storage
                        </h2>
                        <p>
                          {saved
                            ? "Retained files stay in this client workspace until you delete them."
                            : "Temporary documents use memory only (192 MiB for files and previews). Closing the session loses these documents. Closing a browser tab alone does not stop the launcher."}{" "}
                          Duplicate checks cover only retained documents.
                          Downloads remain outside the workspace.
                        </p>
                      </div>
                    </section>
                    <Policies
                      onDraftChange={setPolicyDraft}
                      busy={busy}
                      working={working}
                      refresh={refresh}
                      saved={saved}
                    />
                    <Operations saved={saved} />
                  </>
                ) : (
                  <>
                    {view === "Workspace" && (
                      <UploadPanel
                        kind={kind}
                        type={type}
                        saved={saved}
                        busy={busy}
                        compact={!!items?.length}
                        working={working}
                        fail={fail}
                        onUploaded={async (id) => {
                          await refresh();
                          await show(id);
                        }}
                      />
                    )}
                    {summary && view === "Dashboard" && (
                      <Dashboard summary={summary} go={go} busy={busy} />
                    )}
                    {removing && <p role="status">Deleting document…</p>}
                    {view === "Documents" && (
                      <ToggleGroup
                        className="document-views"
                        label="Document view"
                        options={{ "All records": null, Vendors: null }}
                        value={vendors ? "Vendors" : "All records"}
                        onValueChange={(value) => {
                          setVendors(value === "Vendors");
                          setFilter("");
                          setOptions(defaultOptions);
                          search("");
                        }}
                      />
                    )}
                    {view === "Documents" && vendors ? (
                      <Vendors open={show} />
                    ) : items ? (
                      <DocumentHistory
                        items={items}
                        visible={visible}
                        options={options}
                        setOptions={setOptions}
                        busy={busy}
                        view={view}
                        query={query}
                        search={search}
                        filter={filter}
                        setFilter={setFilter}
                        show={show}
                        remove={remove}
                        fail={fail}
                        navigate={navigate}
                      />
                    ) : (
                      !historyError && <p role="status">Loading documents…</p>
                    )}
                  </>
                )}
              </>
            )}
          </>
        )}
        {!doc && <Legal />}
      </main>
    </div>
  );
}
