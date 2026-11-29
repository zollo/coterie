import type { EntryKind } from "../types";

// A poster, or a title card in the party's colors when there's no artwork.
export default function Poster({
  title,
  url,
  kind,
  season,
  size = "md",
}: {
  title: string;
  url: string | null;
  kind: EntryKind;
  season?: number | null;
  size?: "sm" | "md" | "lg";
}) {
  if (url) {
    return (
      <div className={`poster ${size}`}>
        <img src={url} alt="" loading="lazy" draggable={false} />
        {kind === "tv" && season ? <span className="poster-season">S{season}</span> : null}
      </div>
    );
  }
  // A stable hue per title, so a title card always looks the same.
  let h = 0;
  for (const ch of title) h = (h * 31 + ch.charCodeAt(0)) % 360;
  const hue = (h % 50) + 340; // reds through ambers
  return (
    <div
      className={`poster ${size} placeholder`}
      style={{
        background: `linear-gradient(160deg, hsl(${hue % 360} 55% 22%), hsl(${(hue + 20) % 360} 60% 9%))`,
      }}
      aria-hidden
    >
      <span className="poster-kind">{kind === "tv" ? "TV" : "FILM"}</span>
      <span className="poster-title">{title}</span>
      {kind === "tv" && season ? <span className="poster-season">S{season}</span> : null}
    </div>
  );
}
