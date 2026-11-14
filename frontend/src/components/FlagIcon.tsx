import { useId } from "react";

/**
 * Language flags, drawn inline as SVG.
 *
 * Inline rather than image files on purpose: no extra asset to ship, no licence
 * question about flag artwork, and the shape stays sharp at any size and in both
 * themes. Each flag is decorative — the button around it carries the language
 * name, so the graphic is `aria-hidden`.
 */

const FLAG_VIEWBOX: Record<string, string> = {
  // Norway is 22:16; the cross proportions are the official 6-1-2-1-12 by
  // 6-1-2-1-6, which is why the bands are not symmetric.
  no: "0 0 22 16",
  // The Union Jack in its 2:1 ratio.
  en: "0 0 60 30",
};

export function FlagIcon({ language, size = 18 }: { language: string; size?: number }) {
  const viewBox = FLAG_VIEWBOX[language];
  if (!viewBox) return null;
  const height = size;
  const width = language === "en" ? size : Math.round((size * 22) / 16);

  return (
    <svg
      className="flag-icon"
      width={width}
      height={height}
      viewBox={viewBox}
      aria-hidden="true"
      focusable="false"
      role="presentation"
    >
      {language === "no" ? <NorwayFlag /> : <UnionJack />}
    </svg>
  );
}

function NorwayFlag() {
  return (
    <>
      <rect width="22" height="16" fill="#BA0C2F" />
      {/* White cross, 4 units wide, centred on the official vertical offset. */}
      <rect x="6" y="0" width="4" height="16" fill="#fff" />
      <rect x="0" y="6" width="22" height="4" fill="#fff" />
      {/* Blue cross inside it. */}
      <rect x="7" y="0" width="2" height="16" fill="#00205B" />
      <rect x="0" y="7" width="22" height="2" fill="#00205B" />
    </>
  );
}

function UnionJack() {
  // The red diagonals are clipped so they sit inside the white saltire, which
  // is what gives the flag its offset "counterchanged" look. The id must be
  // unique per instance or two flags on one page share a clip.
  const clipId = `uj-${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;

  return (
    <>
      <clipPath id={clipId}>
        <path d="M30,15 h30 v15 z v15 h-30 z h-30 v-15 z v-15 h30 z" />
      </clipPath>
      <rect width="60" height="30" fill="#012169" />
      <path d="M0,0 L60,30 M60,0 L0,30" stroke="#fff" strokeWidth="6" />
      <path
        d="M0,0 L60,30 M60,0 L0,30"
        clipPath={`url(#${clipId})`}
        stroke="#C8102E"
        strokeWidth="4"
      />
      <path d="M30,0 V30 M0,15 H60" stroke="#fff" strokeWidth="10" />
      <path d="M30,0 V30 M0,15 H60" stroke="#C8102E" strokeWidth="6" />
    </>
  );
}
