import axios from "axios";
export const baseURL = import.meta.env.VITE_API_BASE_URL || "/api/v1";
export const api = axios.create({
  baseURL,
  withCredentials: true,
  timeout: 30000,
});
const authClient = axios.create({
  baseURL,
  withCredentials: true,
  timeout: 30000,
});
let access = null,
  pending = null;
let csrf = sessionStorage.getItem("applymind.csrf");
export function setTokens(data) {
  access = data.access_token;
  csrf = data.csrf_token;
  sessionStorage.setItem("applymind.csrf", csrf);
}
export function clearTokens() {
  access = null;
  csrf = null;
  sessionStorage.removeItem("applymind.csrf");
}
export async function refresh() {
  if (!csrf) throw new Error("Sign in to continue");
  if (!pending)
    pending = authClient
      .post("/auth/refresh", null, { headers: { "X-CSRF-Token": csrf } })
      .then((r) => {
        setTokens(r.data);
        return r.data;
      })
      .catch((e) => {
        if (e.response?.status === 401 || e.response?.status === 403) {
          clearTokens();
          window.dispatchEvent(new Event("auth-expired"));
        }
        throw e;
      })
      .finally(() => {
        pending = null;
      });
  return pending;
}
api.interceptors.request.use((config) => {
  if (access) config.headers.Authorization = "Bearer " + access;
  return config;
});
api.interceptors.response.use(
  (r) => r,
  async (error) => {
    const c = error.config;
    if (
      error.response?.status === 401 &&
      c &&
      !c._retried &&
      ![
        "/auth/login",
        "/auth/register",
        "/auth/refresh",
        "/auth/logout",
        "/auth/change-password",
      ].includes(c.url)
    ) {
      c._retried = true;
      await refresh();
      return api(c);
    }
    throw error;
  },
);
export const get = (path, params, signal) =>
  api.get(path, { params, signal }).then((r) => r.data);
export const post = (path, data, config) =>
  api.post(path, data, config).then((r) => r.data);
export const patch = (path, data, config) => api.patch(path, data, config).then((r) => r.data);
export const remove = (path) =>
  api.delete(path, { params: { confirmed: true } }).then((r) => r.data);
export const errorText = (e) =>
  typeof e?.response?.data?.detail === "string"
    ? e.response.data.detail
    : e?.response?.status === 422
      ? "Please check the entered values."
      : e?.code === "ERR_NETWORK"
        ? "Backend unavailable. Check that FastAPI is running."
        : e?.message || "Something went wrong.";
export const login = async (data) => {
  setTokens((await authClient.post("/auth/login", data)).data);
  return get("/auth/me");
};
export const logout = async () => {
  try {
    if (csrf)
      await authClient.post("/auth/logout", null, {
        headers: { "X-CSRF-Token": csrf },
      });
  } finally {
    clearTokens();
  }
};
export const restore = async () => {
  await refresh();
  return get("/auth/me");
};
export async function streamMessage(body, key, signal) {
  let response = await fetch(baseURL + "/chat/stream", {
    method: "POST",
    credentials: "include",
    signal,
    headers: {
      Authorization: "Bearer " + access,
      "Content-Type": "application/json",
      "Idempotency-Key": key,
    },
    body: JSON.stringify(body),
  });
  if (response.status === 401) {
    await refresh();
    response = await fetch(baseURL + "/chat/stream", {
      method: "POST",
      credentials: "include",
      signal,
      headers: {
        Authorization: "Bearer " + access,
        "Content-Type": "application/json",
        "Idempotency-Key": key,
      },
      body: JSON.stringify(body),
    });
  }
  if (!response.ok) {
    let detail;
    try {
      detail = (await response.json()).detail;
    } catch {}
    throw new Error(
      typeof detail === "string"
        ? detail
        : "Chat request failed (" + response.status + ")",
    );
  }
  const reader = response.body.getReader(),
    decoder = new TextDecoder();
  let buffer = "",
    result;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let end;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const frame = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      if (frame.startsWith("event: result"))
        result = JSON.parse(frame.split("\ndata: ")[1]);
    }
  }
  if (!result)
    throw new Error("Response interrupted. Check your conversation history.");
  return result;
}
export const health = () =>
  axios
    .get(baseURL.replace(/\/api\/v1\/?$/, "") + "/health/ai", {
      timeout: 10000,
    })
    .then((r) => r.data);
export async function downloadCSV(params) {
  const { data } = await api.get("/applications/export", {
    params,
    responseType: "blob",
  });
  const url = URL.createObjectURL(data);
  const a = document.createElement("a");
  a.href = url;
  a.download = "applications.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
