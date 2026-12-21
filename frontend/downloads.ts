import { request } from "./api";

const limit = 64 * 1024 * 1024;

function choose(saved: boolean, canEncrypt: boolean): Promise<string> {
  return new Promise((resolve) => {
    const dialog = document.createElement("dialog");
    dialog.dataset.download = "";
    const title = document.createElement("h2");
    title.textContent = "Save private file";
    dialog.setAttribute("aria-label", title.textContent);
    const warning = document.createElement("p");
    warning.id = "file-privacy";
    warning.textContent =
      (canEncrypt
        ? "Open encrypted files in Settings in this workspace. "
        : saved
          ? "Encryption is limited to 64 MiB. "
          : "Encryption requires a retained workspace. ") +
      "Anyone with access to an unencrypted file can read it after the session ends.";
    dialog.setAttribute("aria-describedby", warning.id);
    const actions = document.createElement("div");
    actions.className = "actions";
    const add = (label: string, mode: string) => {
      const button = document.createElement("button");
      button.textContent = label;
      if (mode === "encrypted") button.className = "primary";
      button.onclick = () => dialog.close(mode);
      actions.append(button);
    };
    add("Cancel", "");
    if (canEncrypt) add("Save encrypted", "encrypted");
    add("Save unencrypted", "plain");
    dialog.append(title, warning, actions);
    dialog.onclose = () => {
      dialog.remove();
      resolve(dialog.returnValue);
    };
    document.body.append(dialog);
    dialog.showModal();
  });
}

function save(name: string, file: Blob) {
  if (!sessionStorage.csrf) return;
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}

export async function saveDownload(
  name: string,
  file: Blob,
  kind: "private" | "template" | "archive" = "private",
) {
  if (!sessionStorage.csrf) return;
  if (kind !== "private") return save(name, file);
  const saved = sessionStorage.historyMode === "true";
  const choice = await choose(saved, saved && file.size <= limit);
  if (!choice || !sessionStorage.csrf) return;
  if (choice === "plain") return save(name, file);
  const extension = name.split(".").pop()!.toLowerCase();
  const encrypted = await request(
    "/private-download?extension=" + encodeURIComponent(extension),
    "POST",
    file.slice(0, file.size, "application/octet-stream"),
  );
  save("SumRivet-export.srex", await encrypted.blob());
}

export async function reopenDownload(file: File) {
  if (file.size > limit + 64)
    throw Error(
      "Choose a SumRivet encrypted download up to 64 MiB plus its header.",
    );
  if (
    !confirm(
      "Save an unencrypted copy? Anyone with access to the downloaded copy can read it.",
    )
  )
    return;
  const response = await request(
    "/private-download",
    "POST",
    file.slice(0, file.size, "application/octet-stream"),
  );
  const name = response.headers
    .get("Content-Disposition")
    ?.match(/filename="(SumRivet-export\.[a-z]+)"/)?.[1];
  if (!name) throw Error("Unexpected download format.");
  save(name, await response.blob());
}
