// The Coterie mark: a film reel with a gold play button on a velvet-red rounded square.
// Same artwork as the favicon and app icons in public/ (public/icons/*; source logo.svg).
export default function Logo({ size = 28 }: { size?: number }) {
  return (
    <img
      className="logo"
      src="/icons/logo-256.png"
      width={size}
      height={size}
      alt=""
      aria-hidden
      draggable={false}
    />
  );
}
