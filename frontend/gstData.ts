export const fields = ["value", "taxable", "igst", "cgst", "sgst", "cess"];

type Amounts = Record<string, string | null>;
type Entry = {
  supplier: string;
  number: string;
  date: string;
  source: string;
  original: string;
  amounts: Amounts;
};
type Row = {
  status: string;
  reason: string;
  book: Entry | null;
  portal: Entry | null;
  delta: Amounts;
};
export type Result = {
  form: string;
  engine: string;
  recipient: string;
  period: string;
  registerCount: number;
  statementCount: number;
  excluded: string[];
  valueTolerance: string;
  taxTolerance: string;
  registerHash: string;
  statementHash: string;
  counts: Record<string, number>;
  rows: Row[];
};
