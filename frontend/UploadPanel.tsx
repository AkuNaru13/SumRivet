import { useState } from "react";
import {
  ArrowRight,
  FileSearch,
  LoaderCircle,
  ShieldCheck,
  Upload,
} from "lucide-react";
import { BankEngraving } from "./Brand";
import { request } from "./api";

export function UploadPanel({
  kind,
  type,
  saved,
  compact,
  busy,
  working,
  fail,
  onUploaded,
}: {
  kind: string;
  type: (kind: string) => void;
  saved: boolean;
  compact: boolean;
  busy: boolean;
  working: (busy: boolean) => void;
  fail: (message: string) => void;
  onUploaded: (id: string) => Promise<void>;
}) {
  const [drag, dragging] = useState(false);
  const [job, setJob] = useState("");
  const [uploading, setUploading] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  async function cancel() {
    setCancelling(true);
    try {
      await request("/jobs/" + job + "/cancel", "POST");
    } catch (e) {
      setCancelling(false);
      fail((e as Error).message);
    }
  }
  async function upload(file?: File) {
    setUploading(true);
    fail("");
    working(true);
    try {
      if (file && file.size > 10485760)
        throw Error("Choose a file under 10 MiB.");
      const data = new FormData();
      if (file) {
        data.append("file", file);
        data.append("kind", kind);
      }
      const res = file
        ? await request("/documents", "POST", data, {
            "Idempotency-Key": crypto.randomUUID(),
          })
        : await request("/sample", "POST");
      const { id, jobId } = await res.json();
      setJob(jobId);
      let retries = 0;
      for (;;) {
        let state: { state: string; error: string };
        try {
          state = await (await request("/jobs/" + jobId)).json();
          setRetrying(false);
          retries = 0;
        } catch (e) {
          // A status read can be repeated. Never resubmit the original file.
          if (!sessionStorage.csrf) throw e;
          if (++retries > 2)
            throw Error(
              "Could not check processing status. Reload the page and check Documents before uploading again.",
              { cause: e },
            );
          setRetrying(true);
          await new Promise((resolve) => setTimeout(resolve, 500 * retries));
          continue;
        }
        if (state.state === "review") break;
        if (state.state === "failed") throw Error(state.error);
        await new Promise((resolve) => setTimeout(resolve, 400));
      }
      setJob("");
      setUploading(false);
      await onUploaded(id);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      working(false);
      setJob("");
      setRetrying(false);
      setUploading(false);
      setCancelling(false);
    }
  }
  return (
    <>
      <div className={compact ? "compact-intake" : undefined}>
        <section
          className={"drop panel" + (drag ? " dragging" : "")}
          onDragOver={(e) => {
            e.preventDefault();
            if (!busy && e.dataTransfer.types.includes("Files")) dragging(true);
          }}
          onDragLeave={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget as Node | null))
              dragging(false);
          }}
          onDrop={(e) => {
            e.preventDefault();
            dragging(false);
            if (busy) return;
            const files = e.dataTransfer.files;
            if (files.length !== 1) {
              fail("Drop one document at a time.");
              return;
            }
            upload(files[0]);
          }}
        >
          {!compact && <BankEngraving />}
          <div className="intake-copy">
            {(!compact || drag) && (
              <h2>{drag ? "Drop your file here" : "Add a document"}</h2>
            )}
            <p>Drop a PDF, JPG or PNG here. Limit 10 MiB, 20 pages.</p>
            <div className="actions">
              <select
                aria-label="Document type"
                value={kind}
                disabled={busy}
                onChange={(e) => type(e.target.value)}
              >
                <option value="invoice">Invoice</option>
                <option value="po">Purchase order</option>
                <option value="grn">Goods receipt note</option>
              </select>
              <input
                type="file"
                id="file"
                hidden
                disabled={busy}
                accept=".pdf,.jpg,.jpeg,.png"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) upload(f);
                  e.target.value = "";
                }}
              />
              <button
                className="primary"
                disabled={busy}
                onClick={() => document.getElementById("file")?.click()}
              >
                <Upload size={17} />
                Choose file
              </button>
            </div>
            <button
              className="sample-link"
              disabled={busy}
              onClick={() => upload()}
            >
              <FileSearch size={17} /> Review sample <ArrowRight size={15} />
            </button>
          </div>
        </section>
      </div>
      {uploading && (
        <div role="status" className="row panel progress">
          <span>
            <LoaderCircle />
            {retrying
              ? "Rechecking upload status…"
              : cancelling
                ? "Cancelling…"
                : "Processing locally…"}
          </span>
          {job && (
            <button disabled={cancelling} onClick={cancel}>
              Cancel
            </button>
          )}
        </div>
      )}
      <p className="note">
        <ShieldCheck size={16} />
        Preview · Use synthetic documents only.{" "}
        {saved
          ? "History stays on this PC."
          : "History clears when the session ends."}
      </p>
    </>
  );
}
