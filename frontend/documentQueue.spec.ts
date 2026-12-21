import { test, expect } from "@playwright/test";
import {
  defaultOptions,
  matchingDocuments,
  type Item,
} from "./DocumentHistory";

function record(
  id: string,
  kind: string,
  status: string,
  created: string,
): Item {
  return {
    id,
    kind,
    status,
    created,
    supplier: "Sample " + id,
    number: "INV-" + id,
    total: "",
    revision: 1,
  };
}

const start = new Date(2025, 0, 2, 0, 0, 0).toISOString();
const end = new Date(2025, 0, 2, 23, 59, 59, 999).toISOString();
const records = [
  record("10", "po", "Saved", new Date(2025, 0, 3).toISOString()),
  record("2", "invoice", "Validated", end),
  record("3", "invoice", "Needs review", end),
  record("4", "grn", "Saved", start),
  record("5", "invoice", "Failed validation", start),
  record("6", "invoice", "Awaiting review", new Date(2025, 0, 1).toISOString()),
  record("7", "invoice", "Needs review", "unknown"),
];
function select(
  options: Partial<typeof defaultOptions>,
  query = "",
  status = "",
) {
  return matchingDocuments(records, query, status, {
    ...defaultOptions,
    ...options,
  }).map((item) => item.id);
}

test("added dates include both local boundaries and exclude unknown dates", () => {
  const day = "2025-01-02";
  expect(select({ from: day, through: day })).toEqual(["2", "3", "4", "5"]);
  expect(select({ from: day })).toEqual(["10", "2", "3", "4", "5"]);
  expect(select({ through: day })).toEqual(["2", "3", "4", "5", "6"]);
  expect(select({ from: "2025-01-03", through: day })).toEqual([]);
});
test("type, status and text criteria intersect across the full queue", () => {
  expect(select({ kind: "grn" }, "", "Saved")).toEqual(["4"]);
  expect(select({ kind: "po" }, "  sample 10 ", "Saved")).toEqual(["10"]);
  expect(select({ kind: "invoice" }, "", "Saved")).toEqual([]);
  expect(select({ kind: "invoice" }, "inv-7", "Needs review")).toEqual(["7"]);
  expect(select({ kind: "po" }, "", "Validated")).toEqual([]);
});
test("review priority preserves ties and leaves the original list unchanged", () => {
  expect(select({ sort: "priority" })).toEqual([
    "5",
    "3",
    "7",
    "6",
    "2",
    "10",
    "4",
  ]);
  expect(select({ sort: "supplier" })).toEqual([
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "10",
  ]);
  expect(select({ sort: "oldest" })).toEqual([
    "7",
    "6",
    "5",
    "4",
    "3",
    "2",
    "10",
  ]);
  expect(select({})).toEqual(["10", "2", "3", "4", "5", "6", "7"]);
});
