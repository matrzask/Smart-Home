import type { CSSProperties } from "react";

const paths = {
  home: "m3 10 9-7 9 7M5 9v12h14V9M9 21v-8h6v8",
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
  sun: "M12 3V1M12 23v-2M3 12H1M23 12h-2M4.2 4.2l1.4 1.4m12.8 12.8 1.4 1.4M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0",
  cloud: "M6 19a5 5 0 1 1 0-10 7 7 0 0 1 13-1 5.5 5.5 0 0 1-1 11Z",
  people:
    "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75",
  bolt: "m13 2-9 12h7l-1 8 10-12h-7z",
  wallet:
    "M20 8V5a2 2 0 0 0-2-2H5a3 3 0 0 0 0 6h15v12H5a3 3 0 0 1-3-3V6M20 12h-5v5h5M16 14.5h.01",
  bulb: "M9 18h6M10 22h4M8 14a6 6 0 1 1 8 0c-1 1-1 2-1 4H9c0-2 0-3-1-4",
  temperature: "M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0M12 9v9",
  blinds: "M4 3h16v15H4zM4 7h16M4 11h16M4 15h16M20 18v4",
  volume: "m11 5-6 4H2v6h3l6 4zM15 8a6 6 0 0 1 0 8M18 5a10 10 0 0 1 0 14",
  pause: "M8 4v16M16 4v16",
  play: "m8 4 12 8-12 8z",
  reset: "M3 10a9 9 0 1 1 1 8M3 3v7h7",
  motion: "M5 8a6 6 0 0 1 0 8m4-11a10 10 0 0 1 0 14m4-17a14 14 0 0 1 0 20M2 12h.01",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2",
  arrow: "M5 12h14m-5-5 5 5-5 5",
  chevron: "m9 5 7 7-7 7",
  check: "m5 12 4 4L19 6",
  alert: "m12 3 10 18H2zM12 9v4M12 17h.01",
  sofa: "M4 11V7a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v4M4 19v2m16-2v2M2 12a2 2 0 0 1 4 0v3h12v-3a2 2 0 0 1 4 0v7H2z",
  kitchen: "M4 3v7a3 3 0 0 0 6 0V3M7 3v19M20 22V3c-4 2-5 7-5 11h5",
  bed: "M3 18v3m18-3v3M3 10v8h18v-8M3 13h18M5 10V4h14v6M7 10V7h4v3m2 0V7h4v3",
  star: "m12 3 2.8 5.7L21 9.6l-4.5 4.4 1.1 6.2L12 17.3l-5.6 2.9 1.1-6.2L3 9.6l6.2-.9z",
  bath: "M3 12h18v3a5 5 0 0 1-5 5H8a5 5 0 0 1-5-5zM5 12V5a3 3 0 0 1 6 0M7 20v2m10-2v2",
  door: "M5 21V3l14 2v16M3 21h18M15 12h.01",
  code: "m8 7-5 5 5 5m8-10 5 5-5 5M14 4l-4 16",
  leaf: "M20 3c-10-1-17 3-16 10 1 6 8 7 12 3 3-3 3-8 4-13M4 20 15 9",
  send: "m22 2-7 20-4-9-9-4zM22 2 11 13",
} as const;
export type IconName = keyof typeof paths;

export function Icon({
  name,
  size = 20,
  className = "",
  style,
}: {
  name: IconName;
  size?: number;
  className?: string;
  style?: CSSProperties;
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      style={style}
    >
      <path d={paths[name]} />
    </svg>
  );
}
