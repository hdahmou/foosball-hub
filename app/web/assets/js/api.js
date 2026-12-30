function formatErrorDetail(detail) {
  if (!detail) return "";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object") {
          const rawMsg = String(item.msg || item.message || "").replace(/^Value error,\s*/i, "");
          const loc = Array.isArray(item.loc)
            ? item.loc.filter((part) => part !== "body").join(".")
            : "";
          if (rawMsg && loc) return `${loc.replaceAll("_", " ")}: ${rawMsg}`;
          if (rawMsg) return rawMsg;
        }
        return "";
      })
      .filter(Boolean);
    if (messages.length) return messages.join(". ");
  }
  if (typeof detail === "object") {
    if (typeof detail.message === "string") return detail.message;
    if (typeof detail.msg === "string") return detail.msg;
  }
  return "";
}

export async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");

  // No answer at all: the browser's own message ("Failed to fetch") helps nobody.
  const response = await fetch(path, { ...options, credentials: "same-origin", headers }).catch(() => {
    throw new Error("Check your internet connection");
  });
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json")
    ? await response.json().catch(() => null)
    : await response.text().catch(() => "");

  if (!response.ok) {
    const rawDetail = typeof payload === "object" && payload !== null && "detail" in payload ? payload.detail : payload;
    const message = formatErrorDetail(rawDetail);
    throw Object.assign(new Error(message || `${response.status} ${response.statusText}`), { status: response.status });
  }
  return payload;
}

export function statsSeasonQuery(selectedSeasonId) {
  return selectedSeasonId ? `?season_id=${encodeURIComponent(selectedSeasonId)}` : "";
}
