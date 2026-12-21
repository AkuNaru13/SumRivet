import { useEffect, useState } from "react";
import { AccountPreview } from "./AccountPreview";
import { Appearance } from "./Appearance";
import { Overview } from "./Overview";
import { Legal } from "./Legal";
import { createRoot } from "react-dom/client";
import { start, request, remaining } from "./api";
import { Workspace } from "./Workspace";
import { Brand } from "./Brand";
import "./style.css";
import "./motion.css";

const root = createRoot(document.getElementById("root")!);
function message(text: string) {
  root.render(
    <main className="session">
      <Brand />
      <p role="status">{text}</p>
    </main>,
  );
}
async function close() {
  await request("/session", "DELETE");
  sessionStorage.clear();
  message("Session closed. The local launcher is shutting down.");
}
type Screen = "entry" | "tour" | "workspace";
function App({ saved }: { saved: boolean }) {
  const [renewalFailed, setRenewalFailed] = useState(false);
  const [warning, warn] = useState(false);
  useEffect(() => {
    const end = () => {
      sessionStorage.clear();
      document
        .querySelectorAll<HTMLDialogElement>("dialog[data-download]")
        .forEach((d) => d.close(""));
      message("Session expired. Reopen SumRivet from the local launcher.");
    };
    const check = () => {
      const left = remaining();
      if (!(left > 0)) end();
      else {
        warn(left <= 120000);
        if (left > 120000) setRenewalFailed(false);
      }
    };
    const timer = window.setInterval(check, 1000);
    document.addEventListener("visibilitychange", check);
    window.addEventListener("pageshow", check);
    window.addEventListener("session-expired", end);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
      window.removeEventListener("pageshow", check);
      window.removeEventListener("session-expired", end);
    };
  }, []);
  return (
    <>
      {warning && (
        <div className="expiry-warning" role="alert">
          {renewalFailed
            ? "Could not extend the session. Retry before it expires."
            : "Session ending soon. Save your work."}
          <button
            onClick={() =>
              request("/settings")
                .then(() => {
                  setRenewalFailed(false);
                  warn(false);
                })
                .catch(() => setRenewalFailed(true))
            }
          >
            Stay signed in
          </button>
        </div>
      )}
      <Screens saved={saved} />
    </>
  );
}
function Screens({ saved }: { saved: boolean }) {
  const [screen, setScreen] = useState<Screen>(() =>
    sessionStorage.screen === "workspace"
      ? "workspace"
      : sessionStorage.screen === "tour"
        ? "tour"
        : "entry",
  );
  useEffect(() => {
    if (screen !== "workspace")
      document.querySelector<HTMLElement>("h1")?.focus({ preventScroll: true });
  }, [screen]);
  function navigate(next: Screen) {
    sessionStorage.screen = next;
    setScreen(next);
    window.scrollTo(0, 0);
  }
  if (screen === "workspace")
    return (
      <Workspace
        saved={saved}
        close={close}
        preview={() => navigate("entry")}
      />
    );
  if (screen === "tour")
    return (
      <div className="tour">
        <header>
          <div className="bar">
            <Brand />
            <Appearance />
          </div>
        </header>
        <main>
          <Overview
            label="Open workspace"
            action={() => {
              sessionStorage.guided = "yes";
              navigate("workspace");
            }}
          />
          <Legal />
        </main>
      </div>
    );
  return (
    <AccountPreview
      finish={(signup) =>
        navigate(signup && !sessionStorage.guided ? "tour" : "workspace")
      }
    />
  );
}
message("Opening local workspace…");
start()
  .then((saved) => root.render(<App saved={saved} />))
  .catch((e) => message(e.message));
