import { reopenDownload } from "./downloads";
import { useState } from "react";
import { request } from "./api";

type Snapshot = {
  database: boolean;
  parserVerified: boolean;
  freeMiB: number | null;
  activeJobs: number;
  interrupted: number;
  requests: number;
  errors: number;
  limited: number;
  p95Ms: number;
  status: "ready" | "attention";
  recent: {
    id: string;
    route: string;
    method: string;
    status: number;
    ms: number;
    at: number;
  }[];
};

export function Operations({ saved }: { saved: boolean }) {
  const [sample, setSample] = useState<Snapshot>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function check() {
    setBusy(true);
    setError("");
    try {
      setSample(await (await request("/operations")).json());
    } catch {
      setSample(undefined);
      setError(
        "Could not check this session. Reopen the launcher if it expired.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel operations" aria-label="Session health">
      <div className="gst-bar">
        <h2>Session health</h2>
        <button disabled={busy} onClick={() => void check()}>
          {busy ? "Checking…" : sample ? "Refresh health" : "Check health"}
        </button>
      </div>
      {saved && (
        <details>
          <summary>Open encrypted download</summary>
          <p>
            Choose a .srex file you saved from this workspace. Opening it
            downloads a readable copy. Only open files you trust.
          </p>
          <label>
            Encrypted download (.srex)
            <input
              type="file"
              accept=".srex"
              disabled={busy}
              onChange={async (e) => {
                const file = e.currentTarget.files?.[0];
                e.currentTarget.value = "";
                if (!file) return;
                setBusy(true);
                setError("");
                try {
                  await reopenDownload(file);
                } catch (err) {
                  setError((err as Error).message);
                } finally {
                  setBusy(false);
                }
              }}
            />
          </label>
        </details>
      )}
      {saved && (
        <details>
          <summary>Encrypted backup and recovery</summary>
          <p>
            Close the launcher before copying a workspace. From the installation
            folder, use the commands below with your own client and unused
            backup names.
          </p>
          <p>
            <code>
              .venv\Scripts\python.exe -m backend.recovery backup books dec01
            </code>
          </p>
          <p>
            Keep the recovery passphrase separate from the .srb file in .local.
            Anyone with both can restore the data. To recover into a new client,
            use a fresh name.
          </p>
          <p>
            <code>
              .venv\Scripts\python.exe -m backend.recovery restore dec01
              restored
            </code>
          </p>
        </details>
      )}
      <p>
        Local snapshot on demand. Only the last 200 request summaries stay in
        memory. Closing the session clears them.
      </p>
      {error && <p role="alert">{error}</p>}
      {sample && (
        <>
          <p role="status">
            {sample.status === "ready" ? "Checks passed" : "Needs attention"} ·
            Database {sample.database ? "available" : "unavailable"} · Parser{" "}
            {sample.parserVerified ? "verified at startup" : "unverified"}
          </p>
          <p>
            {sample.freeMiB === null
              ? "Storage unavailable"
              : sample.freeMiB.toLocaleString() +
                " MiB free in " +
                (saved ? "workspace drive" : "session database")}{" "}
            · {sample.activeJobs} active jobs · {sample.interrupted} interrupted
            at startup
          </p>
          {sample.freeMiB !== null && sample.freeMiB < 32 && (
            <p role="alert">Low space. Pause imports and preserve your work.</p>
          )}
          <p>
            {sample.requests} requests · {sample.errors} server errors ·{" "}
            {sample.limited} limited · Recent 95th percentile {sample.p95Ms} ms
          </p>
          <details>
            <summary>Recent request summaries</summary>
            <ol tabIndex={0} aria-label="Latest requests first">
              {sample.recent.map((row) => (
                <li key={row.id}>
                  <strong>{row.status}</strong> {row.method}{" "}
                  <code>{row.route}</code>
                  <br />
                  {new Date(row.at * 1000).toLocaleTimeString()} · {row.ms} ms ·
                  ID {row.id}
                </li>
              ))}
            </ol>
          </details>
        </>
      )}
    </section>
  );
}
