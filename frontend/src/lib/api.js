export function makeIdempotencyKey(prefix = "crm") {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function extractFrappeError(payload, status) {
  if (payload?._server_messages) {
    try {
      const msgs = JSON.parse(payload._server_messages);
      if (Array.isArray(msgs) && msgs.length) {
        const parsed = msgs.map((m) => {
          try {
            const obj = JSON.parse(m);
            return obj.message || m;
          } catch {
            return String(m);
          }
        });
        return parsed.join("\n").replace(/<[^>]+>/g, "");
      }
    } catch {
      return String(payload._server_messages);
    }
  }
  if (payload?.exception) {
    return String(payload.exception).split(":").slice(1).join(":").trim() || String(payload.exception);
  }
  return `Begäran misslyckades (HTTP ${status})`;
}

export async function callCrmApi(method, params = {}, options = {}) {
  const httpMethod = (options.httpMethod || "POST").toUpperCase();
  const headers = {
    Accept: "application/json",
  };
  if (httpMethod !== "GET") {
    headers["Content-Type"] = "application/json";
  }
  if (window.csrf_token && window.csrf_token !== "None") {
    headers["X-Frappe-CSRF-Token"] = window.csrf_token;
  }
  if (options.idempotencyKey) {
    headers["X-CRM-Idempotency-Key"] = options.idempotencyKey;
  }

  let url = `/api/method/${method}`;
  let body;
  if (httpMethod === "GET") {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params || {})) {
      if (v !== undefined && v !== null && v !== "") {
        qs.set(k, typeof v === "object" ? JSON.stringify(v) : String(v));
      }
    }
    const q = qs.toString();
    if (q) url += `?${q}`;
  } else {
    body = JSON.stringify(params || {});
  }

  const response = await fetch(url, {
    method: httpMethod,
    credentials: "include",
    headers,
    body,
  });

  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const err = new Error(extractFrappeError(payload, response.status));
    err.status = response.status;
    err.payload = payload;
    throw err;
  }
  return payload.message;
}
