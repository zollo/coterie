// Small shared helpers.

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Older browsers / insecure origins: fall back to a hidden textarea.
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      return ok;
    } catch {
      return false;
    }
  }
}

// "7.5" / "8" / "—"
export function fmtScore(score: number | null | undefined): string {
  if (score === null || score === undefined) return "—";
  return String(Math.round(score * 100) / 100);
}

export function entryLabel(e: { title: string; kind: string; season: number | null }): string {
  if (e.kind === "tv") return e.season ? `${e.title} · Season ${e.season}` : `${e.title} · Series`;
  return e.title;
}

// A tier for a 0-10 score, for color.
export function scoreTier(score: number | null | undefined): "none" | "low" | "mid" | "high" | "top" {
  if (score === null || score === undefined) return "none";
  if (score >= 9) return "top";
  if (score >= 7) return "high";
  if (score >= 5) return "mid";
  return "low";
}

// The server's clock minus ours, from a response's server_now.
export function clockOffset(serverNow: string): number {
  return new Date(serverNow).getTime() - Date.now();
}

export function relTime(iso: string): string {
  const ms = new Date(iso).getTime() - Date.now();
  const abs = Math.abs(ms);
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  if (abs < 3600_000) return rtf.format(Math.round(ms / 60_000), "minute");
  if (abs < 86400_000) return rtf.format(Math.round(ms / 3600_000), "hour");
  return rtf.format(Math.round(ms / 86400_000), "day");
}

// Only follow same-site paths after sign-in (no //evil.example or full URLs).
export function safeNext(next: string | null | undefined, fallback = "/parties"): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) {
    return fallback;
  }
  return next;
}
