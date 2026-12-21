import { useRef } from "react";
import terms from "../LICENSE.txt?raw";

const [title, copyright, ...paragraphs] = terms.trim().split(/\r?\n\r?\n/);

export function Legal() {
  const dialog = useRef<HTMLDialogElement>(null);
  return (
    <footer className="legal">
      <span>SumRivet · Community License 1.0</span>
      <button
        type="button"
        className="plain"
        onClick={() => dialog.current?.showModal()}
      >
        License and copyright
      </button>
      <dialog aria-labelledby="terms-title" ref={dialog}>
        <h2 id="terms-title">{title}</h2>
        <p>{copyright}</p>
        {paragraphs.map((text) => (
          <p key={text}>{text}</p>
        ))}
        <p>
          Source builds list dependencies in THIRD_PARTY_NOTICES.md. Offline
          packages include notices under <code>notices/</code> and in the
          bundled dependency archives.
        </p>
        <div className="actions">
          <button onClick={() => dialog.current?.close()}>Close</button>
        </div>
      </dialog>
    </footer>
  );
}
