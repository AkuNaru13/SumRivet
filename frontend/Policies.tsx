import { useState, useEffect } from "react";
import { request } from "./api";

const names = {
  total: "Invoice total",
  po: "Missing PO above a total",
  discount: "Line discount",
  gstin: "Either GSTIN missing",
  supplierGSTIN: "Supplier GSTIN missing",
  buyerGSTIN: "Buyer GSTIN missing",
  hsn: "Item HSN missing",
};
type Condition = keyof typeof names;
type Rule = {
  id: string;
  condition: Condition;
  operator: "gt" | "gte" | null;
  threshold: string | null;
  message: string;
  enabled: boolean;
};
type Version = { version: number; created: string | null; rules: Rule[] };
type Preview = {
  checked: number;
  affected: {
    number: string;
    document: string;
    count: number;
    details: string[];
  }[];
};
const baseline: Version = { version: 0, rules: [], created: null };
function template(condition: Condition, id: string): Rule {
  const limited = ["total", "po", "discount"].includes(condition);
  return {
    id,
    condition,
    operator: limited ? "gt" : null,
    threshold: limited ? "" : null,
    message: "",
    enabled: true,
  };
}
function problem(rules: Rule[]) {
  const seen = new Set<string>();
  for (const r of rules) {
    if (r.threshold !== null) {
      if (!/^(0|[1-9]\d{0,11})(\.\d{1,2})?$/.test(r.threshold))
        return "Enter a non-negative threshold with up to 12 digits and two decimal places. Leave out commas.";
      if (
        r.condition === "discount" &&
        !/^(?:\d{1,2}(?:\.\d{1,2})?|100(?:\.00?)?)$/.test(r.threshold)
      )
        return "Discount limits cannot exceed 100%.";
    }
    if (!r.message.trim()) return "Add a review message to each rule.";
    const key = [
      r.condition,
      r.operator,
      r.threshold?.replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, ""),
    ].join("/");
    if (r.enabled && seen.has(key))
      return "Two active rules have the same condition and limit. Change or pause one.";
    if (r.enabled) seen.add(key);
  }
  return "";
}
async function historyPage(
  before?: number,
): Promise<{ items: Version[]; more: boolean }> {
  return (
    await request("/policies" + (before ? "?before=" + before : ""))
  ).json();
}
export function Policies({
  onDraftChange,
  busy,
  working,
  refresh,
  saved,
}: {
  onDraftChange: (dirty: boolean) => void;
  busy: boolean;
  working: (v: boolean) => void;
  refresh: () => Promise<void>;
  saved: boolean;
}) {
  const [history, setHistory] = useState<Version[]>();
  const [more, setMore] = useState(false);
  const [rules, setRules] = useState<Rule[]>([]);
  const [preview, setPreview] = useState<Preview>();
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const head = history?.[0] ?? baseline;
  const dirty = JSON.stringify(rules) !== JSON.stringify(head.rules);
  useEffect(() => {
    onDraftChange(dirty);
  }, [dirty, onDraftChange]);
  function loadPolicies() {
    setError("");
    historyPage()
      .then((page) => {
        setHistory(page.items);
        setMore(page.more);
        setRules(page.items[0]?.rules ?? []);
      })
      .catch((e) => setError(e.message));
  }
  useEffect(loadPolicies, []);
  function edit(next: Rule[], note = "") {
    setRules(next);
    setPreview(undefined);
    setError("");
    setNotice(note);
  }
  async function run(task: "save" | "preview" | "older") {
    if (!history) return;
    setNotice("");
    setError("");
    if (task !== "older" && problem(rules)) {
      setError(problem(rules));
      return;
    }
    working(true);
    try {
      const data = {
        version: head.version,
        rules: rules.map((r) => ({ ...r, message: r.message.trim() })),
      };
      if (task === "older") {
        const page = await historyPage(history[history.length - 1].version);
        setHistory([...history, ...page.items]);
        setMore(page.more);
      } else if (task === "preview") {
        setPreview(
          await (await request("/policies/preview", "POST", data)).json(),
        );
      } else {
        const next: Version = await (
          await request("/policies", "PUT", data)
        ).json();
        if (next.version !== head.version) setHistory([next, ...history]);
        edit(
          next.rules,
          next.version === head.version
            ? "No policy changes."
            : "Saved version " +
                next.version +
                ". Validate invoices again before exporting.",
        );
        await refresh();
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      working(false);
    }
  }
  return (
    <section className="panel policies" aria-label="Workspace policies">
      <div className="policy-bar">
        <h2>Workspace policies</h2>
        <span>
          {!history
            ? error
              ? "Unavailable"
              : "Loading rules…"
            : head.version
              ? "Version " + head.version
              : "No saved rules"}
          {dirty ? " · Draft" : ""}
        </span>
      </div>
      <p>
        Flag invoices for review without changing arithmetic or blocking
        exports.{" "}
        {saved
          ? "History stays in this encrypted workspace."
          : "Rules and history expire when this session ends."}
      </p>
      {history && (
        <>
          {rules.map((r, i) => {
            function patch(change: Partial<Rule>) {
              edit(
                rules.map((item) =>
                  item === r ? { ...item, ...change } : item,
                ),
              );
            }
            return (
              <fieldset key={r.id} disabled={busy}>
                <legend>
                  Rule {i + 1}
                  {!r.enabled ? " · Paused" : ""}
                </legend>
                <div className="policy-fields">
                  <label>
                    Condition
                    <select
                      value={r.condition}
                      onChange={(e) =>
                        patch({
                          ...template(e.target.value as Condition, r.id),
                          message: r.message,
                          enabled: r.enabled,
                        })
                      }
                    >
                      {Object.entries(names).map(([k, v]) => (
                        <option key={k} value={k}>
                          {v}
                        </option>
                      ))}
                    </select>
                  </label>
                  {r.operator && (
                    <>
                      <label>
                        Comparison
                        <select
                          value={r.operator}
                          onChange={(e) =>
                            patch({
                              operator: e.target.value as Rule["operator"],
                            })
                          }
                        >
                          <option value="gt">Greater than</option>
                          <option value="gte">At least</option>
                        </select>
                      </label>
                      <label>
                        {r.condition === "discount"
                          ? "Discount (%)"
                          : "Invoice total (INR)"}
                        <input
                          inputMode="decimal"
                          value={r.threshold ?? ""}
                          onChange={(e) => patch({ threshold: e.target.value })}
                        />
                      </label>
                    </>
                  )}
                </div>
                <div className="policy-bar">
                  <label>
                    Review message
                    <input
                      placeholder="What should the reviewer check?"
                      maxLength={120}
                      value={r.message}
                      onChange={(e) => patch({ message: e.target.value })}
                    />
                  </label>
                  <button onClick={() => patch({ enabled: !r.enabled })}>
                    {r.enabled ? "Pause" : "Enable"}
                  </button>
                  <button
                    onClick={() => edit(rules.filter((item) => item !== r))}
                  >
                    Remove
                  </button>
                </div>
              </fieldset>
            );
          })}
          <div className="policy-bar">
            <button
              disabled={busy || rules.length >= 12}
              onClick={() =>
                edit([...rules, template("total", crypto.randomUUID())])
              }
            >
              Add rule
            </button>
            <span>{rules.length} of 12 rules</span>
          </div>
          {(dirty || rules.length > 0) && (
            <>
              <p>
                Preview checks the latest 50 invoices, including missing inputs.
                Saving changes clears previous validation results. Revalidate to
                export new reports. JSON reports and evidence packs include
                active rules and their messages.
              </p>
              <div className="policy-bar">
                <button disabled={busy} onClick={() => run("preview")}>
                  Preview impact
                </button>
                <button
                  className="primary"
                  disabled={busy || !dirty}
                  onClick={() => run("save")}
                >
                  Save policies
                </button>
                {dirty && (
                  <button disabled={busy} onClick={() => edit(head.rules)}>
                    Discard draft
                  </button>
                )}
              </div>
            </>
          )}
          {preview && (
            <div role="status">
              <h3>
                {preview.affected.length} of {preview.checked} invoices flagged
                by {dirty ? "this draft" : "current policies"}
              </h3>
              {preview.affected.map((a, i) => (
                <details key={i}>
                  <summary>
                    {a.number} · {a.document} · {a.count} for review
                  </summary>
                  {a.details.map((d, j) => (
                    <p key={j}>{d}</p>
                  ))}
                  {a.count > 3 && (
                    <p>Only the first three findings are shown.</p>
                  )}
                </details>
              ))}
            </div>
          )}
          {history.length > 0 && (
            <details>
              <summary>Version history</summary>
              <p>
                Loading a version replaces the draft. Save to publish it as a
                new version in this workspace.
              </p>
              {[...history, ...(more ? [] : [baseline])].map((v) => (
                <div className="policy-entry" key={v.version}>
                  <strong>
                    {v.created
                      ? "Version " +
                        v.version +
                        " · " +
                        new Date(v.created).toLocaleString()
                      : "Initial settings"}
                  </strong>
                  {v.rules.length === 0 && <p>No rules</p>}
                  {v.rules.map((r) => (
                    <p key={r.id}>
                      {r.enabled ? "" : "Paused · "}
                      {names[r.condition]}{" "}
                      {r.operator &&
                        (r.operator === "gt" ? ">" : "≥") +
                          " " +
                          r.threshold +
                          (r.condition === "discount" ? "%" : " INR")}{" "}
                      · {r.message}
                    </p>
                  ))}
                  {v !== head && (
                    <button
                      disabled={busy}
                      onClick={() =>
                        (!dirty ||
                          confirm("Replace the unsaved policy draft?")) &&
                        edit(
                          v.rules,
                          "Loaded version " +
                            v.version +
                            " for editing. Review and save the draft.",
                        )
                      }
                    >
                      Load version {v.version}
                    </button>
                  )}
                </div>
              ))}
              {more && (
                <button disabled={busy} onClick={() => run("older")}>
                  Older versions
                </button>
              )}
            </details>
          )}
        </>
      )}
      {notice && <p role="status">{notice}</p>}
      {error && (
        <div role="alert" className="error-banner">
          <span>{error}</span>
          {!history && (
            <button disabled={busy} onClick={loadPolicies}>
              Retry policies
            </button>
          )}
        </div>
      )}
    </section>
  );
}
