import { useEffect, useState } from "react";
import {
  ArrowRight,
  Play,
  Square,
  MessageCircleQuestion,
  FileInput,
  ScanSearch,
  FileCheck2,
} from "lucide-react";
import {
  allStatuses,
  type summarizeDocuments,
  statusIcons,
} from "./DocumentHistory";

const steps = [
  {
    title: "Add a document",
    icon: FileInput,
    body: "Choose the document type in Workspace. Drop in one synthetic PDF, JPG or PNG at a time, up to 10 MiB and 20 pages.",
    image: "Example invoice with a total of 1,131.00",
  },
  {
    title: "Check the figures",
    icon: ScanSearch,
    body: "Select a field to compare it with the original. Choose Validate invoice. Here the printed total is ₹10 higher than expected.",
    image:
      "Example showing the printed total of 1,131.00 against the expected 1,121.00",
  },
  {
    title: "Export the report",
    icon: FileCheck2,
    body: "Resolve differences and validate any edits. Export a PDF, CSV or JSON report. Downloads stay on this PC after the session ends.",
    image: "Example report with one failed check and four passed checks",
  },
];

function ReportArt() {
  return (
    <g>
      <g className="phone">
        <rect
          x="53"
          y="19"
          width="166"
          height="292"
          rx="28"
          fill="#0b1929"
          stroke="#8ebfc8"
          strokeWidth="3"
        />
        <rect x="111" y="31" width="50" height="6" rx="3" fill="#52718b" />
        <text x="71" y="75" fontSize="17" fontWeight="700" fill="#fff">
          Report preview
        </text>
        <text x="71" y="98" fontSize="14" fill="#bdd7ef">
          INV-004
        </text>
        {["4 passed", "1 failed"].map((status, i) => (
          <g key={status} className="notice">
            <rect
              x="67"
              y={116 + i * 55}
              width="138"
              height="45"
              rx="8"
              fill={i ? "#ffdfca" : "#bcf8e7"}
            />
            <text
              x="82"
              y={144 + i * 55}
              fontSize="17"
              fill="#102437"
              fontWeight="600"
            >
              {status}
            </text>
          </g>
        ))}
        <text x="71" y="249" fontSize="14" fill="#bdd7ef">
          Grand total
        </text>
        <text x="71" y="276" fontSize="21" fill="#ffce98">
          +₹10.00
        </text>
      </g>
      <g fontFamily="Consolas,monospace" fontSize="15">
        <rect
          x="229"
          y="85"
          width="196"
          height="160"
          rx="12"
          fill="#0b1929"
          stroke="#6895a9"
        />
        <text x="245" y="114" fill="#c6d7ee">
          JSON example
        </text>
        <path d="M229 128h196" stroke="#355670" />
        <g fill="#88f6d8" className="snippet">
          {["{", '  "passed": 4,', '  "failed": 1', "}"].map((line, i) => (
            <text key={line} x="245" y={153 + i * 24} xmlSpace="preserve">
              {line}
            </text>
          ))}
        </g>
      </g>
    </g>
  );
}

function InvoiceArt({ step }: { step: number }) {
  return (
    <svg
      className="invoice-art"
      viewBox="0 0 440 330"
      role="img"
      aria-label={steps[step].image}
    >
      {step === 2 ? (
        <ReportArt />
      ) : (
        <>
          <g transform="rotate(-6 200 170)" fill="#3965a3" stroke="#759cd3">
            <rect x="61" y="37" width="232" height="268" rx="5" />
            <path d="M78 69h127M78 81h70M78 126h190M78 146h190M78 166h190M78 186h190" />
          </g>
          <rect x="98" y="17" width="246" height="288" rx="5" fill="#fff" />
          <g fill="#132c50" fontFamily="Segoe UI, sans-serif">
            <text x="119" y="53" fontSize="19" fontWeight="700">
              Sample Books
            </text>
            <text x="119" y="75" fontSize="12" fill="#455c80">
              Invoice · INV-004
            </text>
            <path stroke="#c4d2e3" d="M119 92h204M119 193h204" />
            {[
              ["Ledger × 2", "1,000.00"],
              ["Discount", "−50.00"],
              ["Total tax", "171.00"],
            ].map(([label, amount], i) => (
              <g
                key={label}
                fontSize="14"
                transform={"translate(119 " + (118 + 28 * i) + ")"}
              >
                <text>{label}</text>
                <text x="204" textAnchor="end" fontFamily="Consolas,monospace">
                  {amount}
                </text>
              </g>
            ))}
            <g key={step} className="art-action">
              <rect
                x="111"
                y="205"
                width="220"
                height="40"
                rx="4"
                fill="#e4efff"
                stroke="#2268dc"
              />
              <text x="120" y="230" fontSize="14" fontWeight="600">
                Total due
              </text>
              <text
                x="320"
                y="230"
                fontSize="16"
                textAnchor="end"
                fontWeight="700"
                fill="#134894"
              >
                1,131.00
              </text>
              {step === 1 ? (
                <g>
                  <rect
                    x="153"
                    y="252"
                    width="231"
                    height="42"
                    rx="5"
                    fill="#ffe4d6"
                  />
                  <text
                    x="169"
                    y="278"
                    fontSize="15"
                    fontWeight="600"
                    fill="#9b3410"
                  >
                    Expected ₹1,121.00
                  </text>
                </g>
              ) : (
                <text x="119" y="276" fontSize="12" fill="#455c80">
                  Synthetic example
                </text>
              )}
            </g>
          </g>
        </>
      )}
    </svg>
  );
}

export function Overview({
  action,
  label,
}: {
  action: () => void;
  label: string;
}) {
  const [step, choose] = useState(0);
  const [countdown, setCountdown] = useState<number | null>(null);
  const [explain, setExplain] = useState(false);
  const playing = countdown !== null;
  useEffect(() => {
    if (!playing) return;
    function stop() {
      setCountdown(null);
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") stop();
    }
    document.addEventListener("visibilitychange", stop);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("visibilitychange", stop);
      document.removeEventListener("keydown", onKey);
    };
  }, [playing]);
  useEffect(() => {
    if (countdown === null) return;
    const timer = window.setTimeout(
      () => {
        if (countdown > 0) {
          if (countdown === 1) choose(0);
          setCountdown(countdown - 1);
        } else if (step < steps.length - 1) choose(step + 1);
        else setCountdown(null);
      },
      countdown > 0 ? 1000 : 8000,
    );
    return () => window.clearTimeout(timer);
  }, [countdown, step]);
  function select(index: number) {
    setCountdown(null);
    setExplain(false);
    choose(index);
  }
  return (
    <section className="guide">
      <div className="guide-intro">
        <div className="section-kicker">
          <ScanSearch size={16} /> Guided example
        </div>
        <h1 tabIndex={-1}>Check invoices before you post them</h1>
        <p>
          Follow a sample invoice from upload to report. See how a ₹10
          difference appears and where to check it.
        </p>
      </div>
      <div className="guide-body">
        <div className="steps">
          <div
            className="tour-steps"
            role="group"
            aria-label="Walkthrough steps"
          >
            {steps.map(({ title, icon: Icon }, index) => (
              <button
                key={title}
                aria-pressed={index === step}
                aria-controls="tour-instructions"
                onClick={() => select(index)}
              >
                <span className="step-symbol">
                  <Icon size={19} />
                </span>
                {title}{" "}
                <small aria-hidden="true">
                  {String(index + 1).padStart(2, "0")}
                </small>
              </button>
            ))}
          </div>
          <div
            className="tour-instructions"
            id="tour-instructions"
            aria-live="polite"
          >
            {steps.map(({ title, body }, index) => (
              <p key={title} aria-hidden={step !== index}>
                {body}
              </p>
            ))}
          </div>
          <section className="question">
            <button
              aria-expanded={explain}
              aria-controls="example-answer"
              onClick={() => {
                select(1);
                setExplain(!explain);
              }}
            >
              <MessageCircleQuestion size={18} />
              Why is the sample ₹10 over?
            </button>
            <p id="example-answer" hidden={!explain}>
              ₹1,000 − ₹50 + ₹171 = ₹1,121. The invoice shows ₹1,131. Check the
              original for another charge before correcting it.
            </p>
          </section>
        </div>
        <figure>
          <div key={step} className="scene">
            {step === 0 && (
              <div className="file-columns" aria-hidden="true">
                {[
                  ["PDF", "JPG", "PNG"],
                  ["PNG", "PDF", "JPG"],
                ].map((column, i) => (
                  <div key={i}>
                    {column.map((ext) => (
                      <span key={ext}>{ext}</span>
                    ))}
                  </div>
                ))}
              </div>
            )}
            <InvoiceArt step={step} />
            {countdown === 0 && (
              <span aria-hidden="true" className="tour-clock" />
            )}
          </div>
          <figcaption>
            <span aria-live="polite">
              {countdown
                ? "Starting in " + countdown
                : step + 1 + " / 3 · " + steps[step].title}
            </span>
            <button
              onClick={() => {
                setExplain(false);
                setCountdown(countdown === null ? 3 : null);
              }}
            >
              {countdown === null ? (
                <>
                  <Play size={15} />
                  Play tour
                </>
              ) : (
                <>
                  <Square size={15} />
                  Stop tour
                </>
              )}
            </button>
          </figcaption>
        </figure>
      </div>
      <div className="row">
        <p>
          Preview for synthetic documents only. A passed check does not
          establish GST compliance.
        </p>
        <button className="primary" onClick={action}>
          {label}
          <ArrowRight size={16} />
        </button>
      </div>
    </section>
  );
}

export function Dashboard({
  summary,
  go,
  busy,
}: {
  summary: ReturnType<typeof summarizeDocuments>;
  go: (name: string, status?: string) => void;
  busy: boolean;
}) {
  const { invoices, orders, receipts, counts } = summary;
  const groups = allStatuses
    .filter((s) => s !== "Saved")
    .map((status) => ({
      status,
      count: counts.get(status) ?? 0,
    }));
  const priority = [
    "Failed validation",
    "Needs review",
    "Awaiting review",
  ].find((s) => counts.get(s));
  return (
    <section className="balance panel">
      <div className="row">
        <div>
          <h2>Invoice status</h2>
          <p>
            {invoices} {invoices === 1 ? "invoice" : "invoices"} · {orders}{" "}
            {orders === 1 ? "purchase order" : "purchase orders"}
            {receipts > 0 &&
              " · " + receipts + " GRN" + (receipts === 1 ? "" : "s")}
          </p>
        </div>
        {priority && (
          <button disabled={busy} onClick={() => go("Documents", priority)}>
            {priority === "Failed validation"
              ? "Investigate failures"
              : "Review invoices"}
            <ArrowRight size={16} />
          </button>
        )}
      </div>
      <div className="breakdown">
        {groups.map(({ status, count }) => {
          const Icon = statusIcons[status];
          return (
            <button
              key={status}
              data-status={status}
              aria-label={"Show " + status + " invoices (" + count + ")"}
              disabled={busy || !count}
              onClick={() => go("Documents", status)}
            >
              <Icon size={16} />
              {status}
              <strong>{count}</strong>
              <span className="share" aria-hidden="true">
                <span
                  style={{
                    width: invoices ? (100 * count) / invoices + "%" : "0%",
                  }}
                />
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
