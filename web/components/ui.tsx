import { useState, type ReactNode } from "react";
import { Case, Role, Scope, amount } from "@/lib/domain";

const paths = {
  home: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  cases: "M2.5 7V5q0-2 2-2H10l3 3h6.5q2 0 2 2v10q0 2-2 2h-15q-2 0-2-2ZM3 10h18",
  plan: "M3 6h4m4 0h10M3 12h10m4 0h4M3 18h5m4 0h9M7 4h4v4H7zM13 10h4v4h-4zM8 16h4v4H8z",
  reviews: "M8 5H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-3M8 3h8v4H8zM8 14l3 3 6-6",
  report: "M5 3h9l5 5v13H5zM14 3v6h5M9 17v-3m3 3v-6m3 6v-4",
  quality: "M3 6a9 3 0 1 0 18 0A9 3 0 1 0 3 6M3 6v12a9 3 0 1 0 18 0V6M3 12a9 3 0 1 0 18 0",
  external: "M5 19 19 5M6 5h13v13",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  back: "M20 12H4m6-6-6 6 6 6",
  right: "m9 6 6 6-6 6",
  down: "m5 9 7 7 7-7",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  menu: "M3 6h18M3 12h18M3 18h18",
  calendar: "M4 5h16v16H4zM8 3v5m8-5v5M4 10h16",
  spend: "M4 5h14V3L4 5v15h16v-5M4 8h16v3m-4 0h5v5h-5a2.5 2.5 0 1 1 0-5",
  forecast: "m3 17 6-6 4 4 8-9m-7 0h7v7",
  shield: "M12 2 3.5 5v6C3.5 16.5 8 20 12 22c4-2 8.5-5.5 8.5-11V5ZM12 7v5m0 3v.3",
  pie: "M12 3a9 9 0 1 0 9 9h-9ZM15 2.5V9h6.5A8 8 0 0 0 15 2.5Z",
  check: "m4 12 5 5L20 6",
  search: "M3 10a7 7 0 1 0 14 0 7 7 0 1 0-14 0m12 5 6 6",
  reset: "M3 5v6h6M3 11a9 9 0 1 1 2.6 7",
  clock: "M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M12 7v5l3 2",
  close: "m5 5 14 14M5 19 19 5",
  lock: "M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3m-4 4v3",
  print: "M7 8V3h10v5M6 17H3V8h18v9h-3M7 14h10v7H7zm9-3h1",
  plus: "M5 12h14M12 5v14",
  signal: "M3 12h4l3-8 4 16 3-8h4",
  spark: "m12 2 2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5Z",
  github: "M9 22v-3c-4 1-4-2-5-2.5M15 22v-4a3 3 0 0 0-1-2.2c4-.4 7-2.1 7-6.4a5.5 5.5 0 0 0-1.5-3.8 5 5 0 0 0 0-3.6S18 1.4 15 3.3a12 12 0 0 0-6 0C6 1.4 4.5 2 4.5 2a5 5 0 0 0 0 3.6A5.5 5.5 0 0 0 3 9.4c0 4.3 3 6 7 6.4A3 3 0 0 0 9 18v1",
};
export type IconKey = keyof typeof paths;
export function Icon({ name, size = 18 }: { name: IconKey; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
    <path d={paths[name]}/>
  </svg>;
}

export function Brand() {
  return <a className="brand" href="#overview" aria-label="Aegis home">
    <svg width="37" height="37" viewBox="0 0 40 40" aria-hidden="true">
      <path fill="#a19bff" d="M20 2 37 9v10L20 12 3 19V9Z"/>
      <path fill="#60e0c5" d="M3 22 16 17v9l4 2.5 4-2.5v-9l13 5-17 16Z"/>
    </svg>Aegis
  </a>;
}

export function CloudMark({ cloud }: { cloud: Case["cloud"] }) {
  return <span className="cloud-mark">
    {cloud === "AWS" ? <svg viewBox="0 0 22 20" fill="none" aria-hidden="true">
      <path d="m11 1 9 5-9 5-9-5Z" fill="#ffb646"/><path d="M2 9v5l9 5v-5Z" fill="#e58417"/><path d="M20 9v5l-9 5v-5Z" fill="#f39d1e"/>
    </svg> : <svg viewBox="0 0 22 20" fill="none" aria-hidden="true">
      <path d="M8 1h6L7 19H0Z" fill="#277ed8"/><path d="M14 1l8 18h-7L9 14h6l-4-7Z" fill="#3bb9f3"/>
    </svg>}{cloud}
  </span>;
}

export function Filter({ scope, setScope }: { scope: Scope; setScope: (scope: Scope) => void }) {
  return <div className="seg scope" role="group" aria-label="Filter cloud">
    {(["All", "AWS", "Azure"] as Scope[]).map(s => <button key={s} aria-pressed={scope === s} onClick={() => setScope(s)}>
      {s === "All" ? "All clouds" : <CloudMark cloud={s}/>}
    </button>)}
  </div>;
}

export function Title({ title, subtitle, children }: { title: string; subtitle: ReactNode; children?: ReactNode }) {
  return <div className="title-row">
    <div><h1>{title}</h1><p>{subtitle}</p></div>
    {children && <div className="title-actions">{children}</div>}
  </div>;
}

export function Money({ value }: { value: number }) {
  return <span title={amount(value, true)}>{amount(value)}</span>;
}

export function Badge({ value }: { value: string }) {
  return <span className={"badge " + value.toLowerCase()}>{value}</span>;
}

export function Roles({ roles }: { roles: Role[] }) {
  return <span className="roles">{roles.map(r => <span key={r}>{r}</span>)}</span>;
}

export function Downloads({ options }: { options: Record<string, () => void> }) {
  const [open, setOpen] = useState(false);
  return <div className="downloads" onKeyDown={e => {
    if (e.key === "Escape") {
      setOpen(false);
      e.currentTarget.querySelector("button")?.focus();
    }
  }} onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false); }}>
    <button className="btn" aria-expanded={open} onClick={() => setOpen(!open)}>
      <Icon name="download" size={16}/>Export<Icon name="down" size={13}/>
    </button>
    {open && <div className="popover">{Object.entries(options).map(([label, handler]) =>
      <button key={label} onClick={() => { setOpen(false); handler(); }}>{label}</button>
    )}</div>}
  </div>;
}
