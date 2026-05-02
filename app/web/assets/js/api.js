export async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");

  const response = await fetch(path, { ...options, credentials: "same-origin", headers });
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json")
    ? await response.json().catch(() => null)
    : await response.text().catch(() => "");

  if (!response.ok) {
    const detail = typeof payload === "object" && payload?.detail ? payload.detail : payload;
    throw new Error(detail || `${response.status} ${response.statusText}`);
  }
  return payload;
}

export function statsSeasonQuery(selectedSeasonId) {
  return selectedSeasonId ? `?season_id=${encodeURIComponent(selectedSeasonId)}` : "";
}
