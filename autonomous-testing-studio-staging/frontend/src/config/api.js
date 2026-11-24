const DEFAULT_API_BASE_URL = "http://127.0.0.1:8011";

const configuredBaseUrl = import.meta.env.VITE_API_BASE_URL?.trim();

const API_BASE_URL_RAW = (
  configuredBaseUrl || DEFAULT_API_BASE_URL
).replace(/\/+$/, "");

let parsedBaseUrl;

try {
  parsedBaseUrl = new URL(API_BASE_URL_RAW);
} catch {
  throw new Error("VITE_API_BASE_URL must be a valid absolute URL.");
}

if (!["http:", "https:"].includes(parsedBaseUrl.protocol)) {
  throw new Error("API base URL must use HTTP or HTTPS.");
}

if (parsedBaseUrl.username || parsedBaseUrl.password) {
  throw new Error("API base URL must not contain credentials.");
}

if (
  parsedBaseUrl.pathname !== "/" ||
  parsedBaseUrl.search ||
  parsedBaseUrl.hash
) {
  throw new Error("API base URL must contain only the scheme, host and optional port.");
}

if (import.meta.env.PROD && parsedBaseUrl.protocol !== "https:") {
  throw new Error("HTTPS is required for production API connections.");
}

export const API_BASE_URL = API_BASE_URL_RAW;

export function getApiUrl(path) {
  if (typeof path !== "string" || !path.trim()) {
    throw new TypeError("API path must be a non-empty string.");
  }

  const normalizedPath = path.trim();

  if (
    /^[a-z][a-z\d+.-]*:/i.test(normalizedPath) ||
    normalizedPath.startsWith("//") ||
    normalizedPath.includes("\\") ||
    /[\u0000-\u001f\u007f]/.test(normalizedPath)
  ) {
    throw new TypeError("Only relative paths on the configured API origin are allowed.");
  }

  const pathWithoutQuery = normalizedPath.split(/[?#]/, 1)[0];

  for (const segment of pathWithoutQuery.split("/")) {
    let decodedSegment;

    try {
      decodedSegment = decodeURIComponent(segment);
    } catch {
      throw new TypeError("API path contains invalid URL encoding.");
    }

    if (decodedSegment === "." || decodedSegment === "..") {
      throw new TypeError("API path traversal is not allowed.");
    }
  }

  const targetUrl = new URL(
    normalizedPath.replace(/^\/+/, ""),
    `${API_BASE_URL}/`
  );

  if (targetUrl.origin !== parsedBaseUrl.origin) {
    throw new TypeError("API request must use the configured backend origin.");
  }

  return targetUrl.toString();
}
