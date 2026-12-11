const glyphs = {
  logo: "M3 6l9-4 9 4-9 4-9-4z M3 11l9 4 9-4 M3 16l9 4 9-4",
  home: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  collection: "M3 6h18v14H3z M5 6V3h14v3 M9 11h6",
  list: "M8 5h13 M8 12h13 M8 19h13 M3 5h.1 M3 12h.1 M3 19h.1",
  clock: "M12 7v5l3 2 M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0z",
  database: "M3 6c0-1.7 4-3 9-3s9 1.3 9 3-4 3-9 3-9-1.3-9-3z M3 6v6c0 1.65 4 3 9 3s9-1.35 9-3V6 M3 12v6c0 1.65 4 3 9 3s9-1.35 9-3v-6",
  download: "M12 3v12 M7 10l5 5 5-5 M4 16v4h16v-4",
  check: "M5 12l4 4L19 6",
  alert: "M12 8v5 M12 17h.01 M10 3L2 18c-.5 1 .2 2 1.3 2h17.4c1.1 0 1.8-1 1.3-2L14 3c-.4-.75-3.6-.75-4 0z",
  x: "M6 6l12 12 M18 6L6 18",
  search: "M16 16l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0z",
  chevron: "M9 6l6 6-6 6",
  left: "M15 6l-6 6 6 6",
  down: "M6 9l6 6 6-6",
  eye: "M2 12s3.7-6 10-6 10 6 10 6-3.7 6-10 6-10-6-10-6z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0z",
  video: "M3 6h12v12H3z M15 10l6-4v12l-6-4z",
  copy: "M8 8h12v12H8z M16 4H4v12",
  edit: "M4 20l4-1L21 6l-3-3L5 16l-1 4z M15 6l3 3",
  shield: "M12 2l8 3v6c0 5-4 8.5-8 11-4-2.5-8-6-8-11V5l8-3z M8 12l3 3 5-5",
  layers: "M3 7l9-4 9 4-9 4-9-4z M3 12l9 4 9-4 M3 17l9 4 9-4",
} as const;

export type IconName = keyof typeof glyphs;

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round">
      <path d={glyphs[name]} />
    </svg>
  );
}
