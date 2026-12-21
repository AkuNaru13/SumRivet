import { saveDownload } from "./downloads";
import { fields, type Result } from "./gstData";

const header = [
  "recipient_gstin",
  "period",
  "supplier_gstin",
  "invoice_number",
  "invoice_date",
  ...fields,
];

function cell(value: string) {
  const safe =
    /^[=+\-@＝＋－＠]/.test(value.trimStart()) && !/^-\d+\.\d{2}$/.test(value)
      ? "'" + value
      : value;
  return '"' + safe.replaceAll('"', '""') + '"';
}

// Keep only a small batch of serialized rows on the JS heap at a time.
export function csvBlob(rows: Iterable<string[]>) {
  const chunks: BlobPart[] = ["\ufeff"];
  let first = true;
  const batch: string[] = [];
  for (const row of rows) {
    batch.push((first ? "" : "\r\n") + row.map(cell).join(","));
    first = false;
    if (batch.length === 512) {
      chunks.push(new Blob([batch.join("")]));
      batch.length = 0;
    }
  }
  if (batch.length) chunks.push(new Blob([batch.join("")]));
  return new Blob(chunks, { type: "text/csv;charset=utf-8" });
}

function* reportRows(result: Result) {
  const columns = ["source", "supplier", "number", "date", "original"] as const;
  const sides = ["register", "statement"];
  yield [
    "engine",
    "form",
    "recipient",
    "period",
    "value_tolerance",
    "tax_tolerance",
    "status",
    "reason",
    ...sides.flatMap((s) => columns.map((c) => s + "_" + c)),
    ...fields.flatMap((k) => ["register_" + k, "statement_" + k, "delta_" + k]),
    "excluded_sections",
    "register_sha256",
    "statement_sha256",
  ];
  const excluded = result.excluded.join(" ");
  for (const r of result.rows)
    yield [
      result.engine,
      result.form,
      result.recipient,
      result.period,
      result.valueTolerance,
      result.taxTolerance,
      r.status,
      r.reason,
      ...[r.book, r.portal].flatMap((e) => columns.map((k) => e?.[k] ?? "")),
      ...fields.flatMap((k) => [
        r.book?.amounts[k] ?? "",
        r.portal?.amounts[k] ?? "",
        r.delta[k] ?? "",
      ]),
      excluded,
      result.registerHash,
      result.statementHash,
    ];
}

export function downloadCsv(result?: Result) {
  const name = result
    ? "SumRivet-" + result.form + "-" + result.period + ".csv"
    : "SumRivet-purchase-register.csv";
  void saveDownload(
    name,
    csvBlob(result ? reportRows(result) : [header]),
    result ? "private" : "template",
  ).catch(() => alert("Could not save the download. Check your workspace."));
}
