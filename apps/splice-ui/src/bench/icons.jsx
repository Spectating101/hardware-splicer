/** One drawn icon set: 16 px grid, 1.5 stroke, round caps. */
const PATHS = {
  spine: "M3 4h3M10 4h3M3 12h3M10 12h3M6 4h4M6 12h4M8 4v8",
  tool: "M10.5 2.5a3 3 0 0 0-3.9 3.9L2.5 10.5l3 3 4.1-4.1a3 3 0 0 0 3.9-3.9l-1.8 1.8-1.7-.4-.4-1.7z",
  plug: "M6 2v3M10 2v3M4.5 5h7v2.5a3.5 3.5 0 0 1-7 0zM8 11v3",
  chevron: "M6 4l4 4-4 4",
  search: "M7 12a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM14 14l-3.5-3.5",
  play: "M5 3.5v9l7-4.5z",
  board: "M2.5 3.5h11v9h-11zM5 6.5h2M9 6.5h2M5 9.5h6",
  chart: "M3 13V3M3 13h10M6 10V8M9 10V5M12 10V7",
  result: "M3.5 2.5h6l3 3v8h-9zM9.5 2.5v3h3M5.5 8.5h5M5.5 11h3",
  console: "M2.5 3.5h11v9h-11zM5 7l2 1.5L5 10M8.5 10.5H11",
  external: "M9 3h4v4M13 3L7.5 8.5M11 9.5v3.5H3V5h3.5",
  close: "M4 4l8 8M12 4l-8 8",
  gate: "M3 13V5l5-2.5L13 5v8M6 13V9h4v4",
  layers: "M8 2.5l5.5 3L8 8.5 2.5 5.5zM2.5 8.5l5.5 3 5.5-3M2.5 11l5.5 3 5.5-3",
  job: "M2.5 5.5h11v7.5h-11zM6 5.5V3.5h4v2M2.5 8.5h11",
  check: "M8 2L3 4v4c0 3.2 2.1 5.3 5 6 2.9-.7 5-2.8 5-6V4L8 2zM5.8 8.2l1.6 1.6 3-3.2",
  download: "M8 2.5v7.5M5 7.5L8 10.5 11 7.5M3 13h10",
  home: "M2.5 7.5L8 3l5.5 4.5v5.5h-4v-3.5h-3V13h-4z",
  settings: "M2.5 5h6M12 5h1.5M2.5 11h1.5M7.5 11h6M10.2 6.7a1.7 1.7 0 1 0 0-3.4 1.7 1.7 0 0 0 0 3.4zM5.8 12.7a1.7 1.7 0 1 0 0-3.4 1.7 1.7 0 0 0 0 3.4z",
  tick: "M3.5 8.5l3 3 6-7",
  plus: "M8 3.5v9M3.5 8h9",
  back: "M10 4L6 8l4 4",
  file: "M4 2.5h5l3 3v8H4zM9 2.5v3h3",
  cube: "M8 2.2l5 2.9v5.8l-5 2.9-5-2.9V5.1zM3 5.1l5 2.9 5-2.9M8 8v5.8",
  projects: "M2.5 4.5V13h11V6h-6L6 4.5zM2.5 4.5V3.5H6l1 1",
  mend: "M6.5 2.5v4M9.5 2.5v4M5 6.5h6v2.5a3 3 0 0 1-6 0zM8 12v2M2 4.5l1.6 1.6M14 4.5l-1.6 1.6",
  device: "M3 2.5h10v11H3zM5.5 5h5v3.5h-5zM5.5 11h1M8 11h2.5",
  help: "M8 14A6 6 0 1 0 8 2a6 6 0 0 0 0 12zM6.2 6.3a1.9 1.9 0 1 1 2.6 1.8c-.5.2-.8.6-.8 1.1v.3M8 11.6v.1",
  down: "M4 6l4 4 4-4",
  ruler: "M2.5 10.5l8-8 3 3-8 8zM5 8l1.4 1.4M7 6l1.4 1.4M9 4l1.4 1.4",
  cut: "M3 2.5h6.5v11H3zM9.5 5.5l4-2M9.5 9.5l4-2M9.5 13l4-2M13.5 3.5v7.5",
  sizes: "M5 2.5h8.5V11H5zM2.5 2.5V11M1.5 2.5h2M1.5 11h2M5 13.5h8.5M5 12.5v2M13.5 12.5v2",
  hide: "M2 8s2.2-4 6-4 6 4 6 4-2.2 4-6 4-6-4-6-4zM3 13.5l10-11",
  target: "M8 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM2.5 5V2.5H5M11 2.5h2.5V5M13.5 11v2.5H11M5 13.5H2.5V11",
  camera: "M2.5 5h2.7l1-1.7h3.6l1 1.7h2.7v8h-11zM8 11a2.2 2.2 0 1 0 0-4.4A2.2 2.2 0 0 0 8 11z",
  cart: "M2 3h1.8l1.4 7h7l1.3-5H4.3M6 13.2v.1M11.5 13.2v.1",
  compare: "M2.5 3h4.5v10H2.5zM9 3h4.5v10H9zM4 6h1.5M4 8.5h1.5M10.5 6H12M10.5 10H12",
  spark: "M8 2l1.4 3.6L13 7l-3.6 1.4L8 12l-1.4-3.6L3 7l3.6-1.4zM12.5 11l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7z",
};

export function Icon({ name, size = 16, className = "" }) {
  return (
    <svg className={`bi ${className}`} width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="currentColor"
      strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d={PATHS[name]} fill={name === "play" ? "currentColor" : "none"} />
    </svg>
  );
}

/** Run outcome mark. Filled = the record shows a result; hollow = not run; dashed = not recorded. */
export function Outcome({ outcome, size = 10 }) {
  const r = size / 2 - 1;
  const c = size / 2;
  const dashed = outcome === "unknown";
  const hollow = outcome === "not_run" || dashed;
  return (
    <svg className={`wb-outcome is-${outcome}`} width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
      <circle cx={c} cy={c} r={r} fill={hollow ? "none" : "currentColor"} stroke="currentColor" strokeWidth="1.5"
        strokeDasharray={dashed ? "2 1.6" : undefined} />
    </svg>
  );
}
