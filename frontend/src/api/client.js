// Thin fetch wrapper.
//
// All API endpoints live under the same origin as the SPA (Vite proxies /api
// in dev; the FastAPI backend serves /api and the static dist/ in prod).
// We send the session cookie automatically (`credentials: 'include'`) and
// raise on non-2xx responses with a typed error.

export class ApiError extends Error {
  constructor(status, body) {
    super(typeof body === "string" ? body : body?.detail ?? `HTTP ${status}`);
    this.status = status;
    this.body = body;
  }
}

async function request(method, path, { body, params } = {}) {
  const url = params ? `${path}?${buildQuery(params)}` : path;
  const init = {
    method,
    credentials: "include",
    headers: {},
  };
  if (body !== undefined) {
    init.headers["content-type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  const resp = await fetch(url, init);
  if (resp.status === 204) return null;
  const data = resp.headers.get("content-type")?.includes("application/json")
    ? await resp.json()
    : await resp.text();
  if (!resp.ok) throw new ApiError(resp.status, data);
  return data;
}

function buildQuery(params) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) {
      // Backend expects comma-separated lists (e.g. `?friends=1,2,3`).
      if (value.length) search.set(key, value.join(","));
    } else {
      search.set(key, String(value));
    }
  }
  return search.toString();
}

export const api = {
  get:   (path, params) => request("GET",   path, { params }),
  post:  (path, body)    => request("POST",  path, { body }),
  patch: (path, body)    => request("PATCH", path, { body }),
  del:   (path)          => request("DELETE", path),
};
