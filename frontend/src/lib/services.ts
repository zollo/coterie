// Mirrors backend/app/services/catalog.py SERVICES (GET /api/services).
export const SERVICES: { key: string; label: string; color: string }[] = [
  { key: "netflix", label: "Netflix", color: "#e50914" },
  { key: "prime", label: "Prime Video", color: "#1399ff" },
  { key: "hulu", label: "Hulu", color: "#1ce783" },
  { key: "max", label: "Max", color: "#7b4dff" },
  { key: "disney", label: "Disney+", color: "#2f6bff" },
  { key: "apple", label: "Apple TV+", color: "#d9d9d9" },
  { key: "paramount", label: "Paramount+", color: "#0064ff" },
  { key: "peacock", label: "Peacock", color: "#f5c518" },
  { key: "plex", label: "Plex", color: "#e5a00d" },
  { key: "rental", label: "Rent / buy", color: "#b0a8a0" },
  { key: "theater", label: "Theater", color: "#d3263a" },
  { key: "other", label: "Other", color: "#8a8079" },
];

export function serviceLabel(key: string | null | undefined): string {
  if (!key) return "";
  return SERVICES.find((s) => s.key === key)?.label ?? key;
}

export function serviceColor(key: string | null | undefined): string {
  return SERVICES.find((s) => s.key === key)?.color ?? "#8a8079";
}
