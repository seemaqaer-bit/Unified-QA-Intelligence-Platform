import { getApiUrl } from "../config/api";

export function apiFetch(path, options) {
  return fetch(getApiUrl(path), options);
}
