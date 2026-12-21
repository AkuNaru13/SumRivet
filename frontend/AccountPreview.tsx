import { ToggleGroup } from "./ToggleGroup";
import { useState } from "react";
import {
  ArrowRight,
  LockKeyhole,
  Monitor,
  LogIn,
  UserPlus,
} from "lucide-react";
import { Brand } from "./Brand";
import { Orbit } from "./Orbit";
import { Appearance } from "./Appearance";
import { Legal } from "./Legal";

export function AccountPreview({
  finish,
}: {
  finish: (signup: boolean) => void;
}) {
  const [signup, setSignup] = useState(false);
  return (
    <main className="entry">
      <aside className="entry-art">
        <Brand />
        <div className="entry-story">
          <h2>
            <span>Check every</span> <span>invoice.</span>
          </h2>
          <p>
            Compare taxes, discounts and totals with the original. Your
            documents stay on this PC.
          </p>
        </div>
        <Orbit />
      </aside>
      <section className="entry-body">
        <div className="entry-tools">
          <Brand />
          <Appearance />
        </div>
        <div className="account-copy">
          <div className="section-kicker">
            <Monitor size={16} /> Local preview
          </div>
          <h1 tabIndex={-1}>{signup ? "Create an account" : "Welcome back"}</h1>
          <p>
            These sample details are read-only. The Windows launcher controls
            access to your workspace.
          </p>
          <ToggleGroup
            className="switcher"
            label="Account screens"
            options={{ "Log in": LogIn, "Sign up": UserPlus }}
            value={signup ? "Sign up" : "Log in"}
            onValueChange={(value) => setSignup(value === "Sign up")}
          />
          <div className="demo-fields" key={String(signup)}>
            {signup && (
              <label>
                Display name
                <LockKeyhole size={15} aria-hidden="true" />
                <input readOnly value="Sample reviewer" />
              </label>
            )}
            <label>
              Local account
              <LockKeyhole size={15} aria-hidden="true" />
              <input readOnly value="sample-books" />
            </label>
            <label>
              Passphrase
              <LockKeyhole size={15} aria-hidden="true" />
              <input type="text" readOnly value="••••••••••••" />
            </label>
            {signup && (
              <label>
                Confirm passphrase
                <LockKeyhole size={15} aria-hidden="true" />
                <input readOnly value="••••••••••••" />
              </label>
            )}
            <button className="primary" onClick={() => finish(signup)}>
              {signup ? "Preview signup" : "Preview login"}
              <ArrowRight size={16} />
            </button>
            <p>
              <LockKeyhole size={15} />{" "}
              {signup && !sessionStorage.guided
                ? "See the tour. No account is created."
                : "Open your local workspace."}
            </p>
          </div>
        </div>
        <Legal />
      </section>
    </main>
  );
}
