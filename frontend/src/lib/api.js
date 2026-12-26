export async function callCrmApi(method, params = {}, options = {}) {
  const headers = {
    "Content-Type": "application/json",
    Accept: "application/json",
  };
  if (window.csrf_token && window.csrf_token !== "None") {
    headers["X-Frappe-CSRF-Token"] = window.csrf_token;
  }
  if (options.idempotencyKey) {
    headers["X-CRM-Idempotency-Key"] = options.idempotencyKey;
  }

  const response = await fetch(`/api/method/${method}`, {
    method: options.httpMethod || "POST",
    credentials: "include",
    headers,
    body: options.httpMethod === "GET" ? undefined : JSON.stringify(params),
  });

  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message =
      payload?._server_messages ||
      payload?.exception ||
      `HTTP ${response.status}`;
    const err = new Error(message);
    err.status = response.status;
    err.payload = payload;
    throw err;
  }
  return payload.message;
}
