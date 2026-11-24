
import { getApiUrl } from "../config/api";

let csrfToken = null;

const CSRF_HEADER_NAME = "X-CSRF-Token";

const CSRF_EXEMPT_PATHS = new Set([
  "/api/auth/login",
  "/api/auth/csrf",
  "/api/users/invitations/accept",
]);

const STATE_CHANGING_METHODS = new Set([
  "POST",
  "PUT",
  "PATCH",
  "DELETE",
]);

export function setCsrfToken(token) {
  csrfToken =
    typeof token === "string" && token.trim()
      ? token
      : null;
}

export function clearCsrfToken() {
  csrfToken = null;
}

export function apiFetch(path, options = {}) {
  const url = getApiUrl(path);
  const requestUrl = new URL(url);
  const method = (options.method || "GET").toUpperCase();

  const headers = new Headers(options.headers || {});

  const requiresCsrf =
    STATE_CHANGING_METHODS.has(method) &&
    !CSRF_EXEMPT_PATHS.has(requestUrl.pathname);

    if (requiresCsrf) {
    if (!csrfToken) {
      return Promise.reject(
        new Error("Request blocked: CSRF token is unavailable.")
      );
    }

    headers.set(CSRF_HEADER_NAME, csrfToken);
  }

  return fetch(url, {
    ...options,
    method,
    credentials: "include",
    headers,
  });
}
