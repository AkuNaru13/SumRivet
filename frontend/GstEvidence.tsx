import { fields, type Result } from "./gstData";

export function GstEvidence({
  r,
  form,
}: {
  r: Result["rows"][number];
  form: string;
}) {
  return (
    <>
      {[r.book, r.portal].map(
        (e, i) =>
          e && (
            <p key={i}>
              {i ? form : "Register"} · {e.source} · {e.supplier} · {e.number} ·{" "}
              {e.date}
              {e.original && " · Original " + e.original}
            </p>
          ),
      )}
      <div
        className="gst-table"
        tabIndex={0}
        role="region"
        aria-label="Amount comparison"
      >
        <table>
          <thead>
            <tr>
              <th>INR</th>
              <th>Register</th>
              <th>Statement</th>
              <th>Difference</th>
            </tr>
          </thead>
          <tbody>
            {fields.map((k) => (
              <tr key={k}>
                <th>{k.toUpperCase()}</th>
                <td>{r.book?.amounts[k] ?? "—"}</td>
                <td>{r.portal?.amounts[k] ?? "—"}</td>
                <td data-changed={!!r.delta[k] && r.delta[k] !== "0.00"}>
                  {r.delta[k] ?? "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
