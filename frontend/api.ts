const base = "/api/v1";
const timeout = 30 * 60 * 1000;
export function remaining() {
  return Number(sessionStorage.validUntil || 0) - Date.now();
}
function expired(): never {
  sessionStorage.clear();
  window.dispatchEvent(new Event("session-expired"));
  throw Error("Session expired. Reopen SumRivet from the launcher.");
}
export async function request(
  path: string,
  method = "GET",
  data?: unknown,
  extra: Record<string, string> = {},
) {
  const launch = path === "/session" && method === "POST";
  const started = Date.now();
  if (!launch && !(remaining() > 0)) return expired();
  const upload = data instanceof FormData || data instanceof Blob;
  const res = await fetch(base + path, {
    method,
    headers: {
      "X-CSRF-Token": sessionStorage.csrf ?? "",
      ...(!upload && data !== undefined
        ? { "Content-Type": "application/json" }
        : {}),
      ...extra,
    },
    body: upload ? data : JSON.stringify(data),
  });
  if (res.status === 401 && !launch) return expired();
  if (res.ok && (launch || sessionStorage.csrf)) {
    sessionStorage.validUntil = String(
      Math.max(started + timeout, Number(sessionStorage.validUntil || 0)),
    );
  }
  if (!res.ok)
    throw Error(
      (await res.json().catch(() => ({}))).message ??
        "Request failed. Reopen your local workspace.",
    );
  return res;
}
export async function start() {
  const token = location.hash.slice(1);
  history.replaceState(null, "", "/");
  if (token) {
    const preference = sessionStorage.appearance;
    sessionStorage.clear();
    if (preference) sessionStorage.appearance = preference;
    const login = await (await request("/session", "POST", { token })).json();
    sessionStorage.csrf = login.csrf;
    sessionStorage.interrupted = String(login.interrupted);
    sessionStorage.historyMode = String(login.persistent);
  }
  if (!sessionStorage.csrf)
    throw Error("Open SumRivet from the local launcher.");
  if (!(remaining() > 0)) return expired();
  return sessionStorage.historyMode === "true";
}
