import { test, expect } from "@playwright/test";
import { csvBlob } from "./gstCsv";

test("GST CSV preserves Unicode, quoting and formula protection", async () => {
  const file = csvBlob([
    ["₹1,000", '"quoted"', "a\nb", " =SUM(A1)", "-5.00", "＠value"],
  ]);
  expect([...new Uint8Array(await file.slice(0, 3).arrayBuffer())]).toEqual([
    239, 187, 191,
  ]);
  expect(await file.text()).toBe(
    '"₹1,000","""quoted""","a\nb","\' =SUM(A1)","-5.00","\'＠value"',
  );
});

test("GST CSV preserves every row at batch boundaries and the import limit", async () => {
  for (const count of [511, 512, 513, 25000]) {
    function* rows() {
      for (let i = 0; i < count; i++) yield [String(i), "0.00"];
    }
    const text = await csvBlob(rows()).text();
    expect(text).toBe(
      Array.from({ length: count }, (_, i) => '"' + i + '","0.00"').join(
        "\r\n",
      ),
    );
  }
});
