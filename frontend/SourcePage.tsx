import { useState } from "react";
export function SourcePage({
  id,
  page,
  box,
  alt = "Document preview",
}: {
  id: string;
  page: number;
  box: number[] | null;
  alt?: string;
}) {
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  if (state === "error")
    return (
      <div className="preview-retry">
        <p role="alert">Couldn’t load source page {page}.</p>
        <button onClick={() => setState("loading")}>Retry preview</button>
      </div>
    );
  return (
    <div className="sheet">
      {state === "loading" && (
        <span className="preview-loading" role="status">
          Loading page {page}…
        </span>
      )}
      <img
        loading="lazy"
        decoding="async"
        src={"/api/v1/documents/" + encodeURIComponent(id) + "/pages/" + page}
        alt={alt}
        onLoad={() => setState("ready")}
        onError={() => setState("error")}
      />
      {state === "ready" && box && (
        <div
          key={box.join(",")}
          className="highlight"
          style={{
            left: box[0] * 100 + "%",
            top: box[1] * 100 + "%",
            width: (box[2] - box[0]) * 100 + "%",
            height: (box[3] - box[1]) * 100 + "%",
          }}
        />
      )}
    </div>
  );
}
