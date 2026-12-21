import { useLayoutEffect, useId, useRef, useState } from "react";
import { Case, Metrics, amount, change, date, metrics, num, percent, short, signed } from "@/lib/domain";
import { Icon, IconKey, Money } from "./ui";

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(650);
  useLayoutEffect(() => {
    if (!ref.current) return;
    setWidth(Math.max(220, ref.current.getBoundingClientRect().width));
    const observer = new ResizeObserver(entries => setWidth(Math.max(220, entries[0].contentRect.width)));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return { ref, width };
}

function Spark({ data }: { data: number[] }) {
  const id = useId().replaceAll(":", "");
  const min = Math.min(...data);
  const span = Math.max(...data) - min || 1;
  const line = data.map((n, i) => (i ? "L" : "M") + (i * 88 / (data.length - 1)).toFixed(1) + " " + (29 - 25 * (n - min) / span).toFixed(1)).join("");
  return <svg viewBox="0 0 88 36" className="spark" aria-hidden="true">
    <defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
      <stop stopColor="currentColor" stopOpacity=".2"/><stop offset="1" stopColor="currentColor" stopOpacity="0"/>
    </linearGradient></defs>
    <path d={line + "V36H0Z"} fill={"url(#" + id + ")"}/>
    <path d={line} stroke="currentColor" strokeWidth="1.7" fill="none" strokeLinejoin="round"/>
  </svg>;
}

export function Stats({ m, cases }: { m: Metrics; cases: Case[] }) {
  const critical = cases.filter(c => c.severity === "Critical" || c.severity === "High").length;
  const cards: [IconKey, string, string, string, number[], string][] = [
    ["spend", "Cloud spend", amount(m.cost), "14d · " + change(m.variance / m.baseline) + " vs baseline", m.latest.map(d => d.cost), amount(m.cost, true)],
    ["pie", "Cloud margin", percent(m.margin), short(m.revenue - m.cost) + " contribution · 14d", m.latest.map(d => 1 - d.cost / (d.revenue || 1)), amount(m.revenue - m.cost, true)],
    ["shield", "Risk exposure", amount(m.exposure), critical + " high or critical · Next 30d", [], amount(m.exposure, true)],
    ["forecast", "Spend forecast", amount(m.projected), "Next 30 days · " + change(m.projected / m.previous - 1) + " vs prior", m.forecast.map(d => d.expected), amount(m.projected, true)],
  ];
  return <section className="stats" aria-label="Financial and security indicators">
    {cards.map(([icon, label, value, note, series, title]) =>
      <div className={"stat card " + icon} key={icon}>
        <span className="stat-title"><span><Icon name={icon} size={16}/></span>{label}</span>
        <div className="stat-body"><strong title={title}>{value}</strong>
          {series.length ? <Spark data={series}/> : <div aria-hidden="true" className="risk-bars">
            {[...cases].sort((a, b) => a.risk - b.risk).map(c =>
              <i key={c.id} style={{ height: c.risk + "%", opacity: .23 + .7 * c.risk / 100 }}/>)}
          </div>}
        </div>
        <small>{note}</small>
      </div>)}
  </section>;
}

type Metric = "Spend" | "Demand" | "Margin";
type Sample = { day: string; actual: number; baseline?: number; low?: number; high?: number };

function tickStep(min: number, max: number) {
  const raw = Math.max(1e-6, (max - min) / 4);
  const power = 10 ** Math.floor(Math.log10(raw));
  return ([1, 1.5, 2, 2.5, 3, 4, 5, 7.5, 10].find(n => n * power >= raw) || 10) * power;
}

export function Trend({ m }: { m: Metrics }) {
  const [metric, setMetric] = useState<Metric>("Spend");
  const [days, setDays] = useState(60);
  const [cursor, setCursor] = useState<number | null>(null);
  const { ref, width } = useWidth();
  const id = useId().replaceAll(":", "");
  const spend = metric === "Spend";
  const past: Sample[] = m.days.slice(-days).map(d => ({
    day: d.day,
    actual: spend ? d.cost : metric === "Demand" ? d.units : 100 * (1 - d.cost / (d.revenue || 1)),
    baseline: spend ? d.baseline : undefined,
  }));
  const future: Sample[] = spend ? m.forecast.map(d => ({ ...d, actual: d.expected })) : [];
  const data = [...past, ...future];
  const values = data.flatMap(p => [p.actual, p.baseline ?? p.actual, p.low ?? p.actual, p.high ?? p.actual]);
  const min = Math.min(...values), max = Math.max(...values);
  const step = tickStep(min, max === min ? min + 1 : max);
  const low = Math.floor(min / step) * step, high = Math.ceil(max / step) * step + (max === min ? step : 0);
  const left = width < 450 ? 50 : 61, right = width - 21, top = 21, bottom = 206;
  const x = (i: number) => left + (right - left) * i / (data.length - 1);
  const y = (n: number) => bottom - (bottom - top) * (n - low) / (high - low);
  const line = (series: Sample[], start: number, get: (s: Sample) => number) =>
    series.map((d, i) => (i ? "L" : "M") + x(i + start).toFixed(1) + "," + y(get(d)).toFixed(1)).join(" ");
  const actual = line(past, 0, d => d.actual);
  const cutoff = past.length - 1;
  const band = line(future, days, d => d.high!) + [...future].reverse().map((d, i) =>
    "L" + x(data.length - 1 - i).toFixed(1) + "," + y(d.low!).toFixed(1)).join(" ") + "Z";
  const focus = Math.min(cursor ?? cutoff, data.length - 1);
  const point = data[focus], projected = focus > cutoff;
  const fmt = (v: number, full = false) => {
    if (spend) return full ? amount(v, true) : short(v);
    if (metric === "Margin") return (+v.toFixed(2)) + "%";
    return full ? num(v) : Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(v);
  };
  const nticks = Math.max(2, Math.floor((right - left) / 100));
  const height = 241;
  return <section className="card trend">
    <div className="section-head">
      <h2>{spend ? "Spend trajectory" : metric === "Margin" ? "Cloud margin" : "Demand volume"}</h2>
      <select value={days} aria-label="History window" onChange={e => { setDays(Number(e.target.value)); setCursor(null); }}>
        {[30, 60, 120].map(n => <option key={n} value={n}>{n} days</option>)}
      </select>
    </div>
    <div className="chart-tabs">
      <div className="legend">
        <span><i/>Actual</span>
        {spend && <><span><i className="dashed"/>Baseline</span><span><i className="projected"/>Forecast</span></>}
      </div>
      <div className="seg" role="group" aria-label="Chart metric">
        {(["Spend", "Demand", "Margin"] as Metric[]).map(value =>
          <button key={value} aria-pressed={metric === value} onClick={() => { setMetric(value); setCursor(null); }}>{value}</button>)}
      </div>
    </div>
    <div ref={ref} className="chart" onPointerLeave={() => setCursor(null)}>
      <svg width="100%" height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
            <stop stopColor="#6d5cfa" stopOpacity=".26"/><stop offset="1" stopColor="#6d5cfa" stopOpacity=".015"/>
          </linearGradient>
        </defs>
        {spend && <rect x={x(cutoff)} y={top} width={right - x(cutoff)} height={bottom - top} fill="#effaf8"/>}
        {Array.from({ length: Math.round((high - low) / step) + 1 }, (_, i) => {
          const value = low + step * i;
          return <g key={i}>
            <line x1={left} x2={right} y1={y(value)} y2={y(value)} stroke="#e2e5ef" strokeDasharray={i ? "3 4" : "0"}/>
            <text x={left - 10} y={y(value) + 4} textAnchor="end">{fmt(value)}</text>
          </g>;
        })}
        {Array.from({ length: nticks + 1 }, (_, i) => {
          const j = Math.round(i * (data.length - 1) / nticks);
          return <text key={j} x={x(j)} y={bottom + 23} textAnchor="middle">{date(data[j].day)}</text>;
        })}
        <path d={actual + "V" + bottom + "H" + left + "Z"} fill={"url(#" + id + ")"}/>
        {spend && <>
          <path d={band} fill="#1fbea3" fillOpacity=".2"/>
          <path d={line(past, 0, d => d.baseline!)} stroke="#9ba4bb" strokeWidth="2" fill="none" strokeDasharray="5 4"/>
          <path d={line([past[cutoff], ...future], cutoff, d => d.actual)} stroke="#009a83" strokeWidth="2.3" strokeLinejoin="round" strokeDasharray="5 3" fill="none"/>
          <line x1={x(cutoff)} x2={x(cutoff)} y1={top} y2={bottom} stroke="#789c9e" strokeDasharray="4 3"/>
        </>}
        <path d={actual} fill="none" stroke="#6153ed" strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round"/>
        {cursor !== null && <line x1={x(focus)} x2={x(focus)} y1={top} y2={bottom} stroke="#283347"/>}
        <circle cx={x(focus)} cy={y(point.actual)} r="7" fill={projected ? "#009a8333" : "#6255ea3a"}/>
        <circle cx={x(focus)} cy={y(point.actual)} r="4.7" stroke="#fff" strokeWidth="2" fill={projected ? "#009a83" : "#6153ed"}/>
      </svg>
      <input type="range" className="chart-control" aria-label={"Inspect daily " + metric.toLowerCase()}
        aria-valuetext={date(point.day, true) + " " + fmt(point.actual, true)}
        min={0} max={data.length - 1} value={focus} onChange={e => setCursor(+e.target.value)}
        onFocus={() => setCursor(focus)} onBlur={() => setCursor(null)}
        style={{ left, width: "calc(100% - " + (left + 21) + "px)" }} onPointerMove={e => {
          const box = e.currentTarget.getBoundingClientRect();
          setCursor(Math.max(0, Math.min(data.length - 1, Math.round((e.clientX - box.left) / box.width * (data.length - 1)))));
        }}/>
      {cursor !== null && <div className="chart-tip" style={{ left: Math.max(1, Math.min(width - 177, x(focus) > width / 2 ? x(focus) - 183 : x(focus) + 10)) }}>
        <b>{date(point.day, true)}</b>
        <div>{projected ? "Forecast" : "Actual"}<b>{fmt(point.actual, true)}</b></div>
        {point.baseline !== undefined && <div>Baseline<b>{fmt(point.baseline, true)}</b></div>}
        {point.low !== undefined && <><div>Lower<b>{fmt(point.low, true)}</b></div><div>Upper<b>{fmt(point.high!, true)}</b></div></>}
      </div>}
    </div>
    <div className="chart-note">
      <Icon name="signal" size={16}/>
      {spend ? <span>30-day forecast range <b title={amount(m.low, true) + " to " + amount(m.high, true)}>{amount(m.low)} – {amount(m.high)}</b></span>
        : metric === "Margin" ? "Daily revenue less cloud cost, divided by revenue." : "Total usage units recorded each day."}
    </div>
  </section>;
}

export function Attribution({ m }: { m: Metrics }) {
  const sum = Math.abs(m.demand) + Math.abs(m.rate) || 1;
  return <section className="card padded attribution">
    <h2>What drove spend?</h2>
    <p>Last 14 days compared with expected spend</p>
    <div className="figure">{signed(m.variance)} <small>{change(m.variance / m.baseline)}</small></div>
    <div className="mix"><i style={{ width: 100 * Math.abs(m.demand) / sum + "%" }}/></div>
    <div className="split-row"><span><i/>Demand volume</span><b>{signed(m.demand)}</b></div>
    <div className="split-row"><span><i/>Unit cost</span><b>{signed(m.rate)}</b></div>
    <p className="footnote">Bar widths show the absolute contribution of each driver. Their signed values sum to the spend variance.</p>
    <div className="pair"><span>Expected<b><Money value={m.baseline}/></b></span><span>Observed<b><Money value={m.cost}/></b></span></div>
  </section>;
}

const colors = { Contain: "#d34a6b", Investigate: "#cb801a", Optimize: "#6955e7", Monitor: "#0a9a7a" };
export function RiskMap({ cases }: { cases: Case[] }) {
  const points = cases.map(c => {
    const m = metrics([c]);
    return { c, v: m.variance / m.baseline };
  });
  const max = Math.max(.1, ...points.map(d => d.v)) * 1.08;
  const min = Math.min(0, ...points.map(d => d.v));
  const biggest = Math.max(...cases.map(c => c.exposure)) || 1;
  const [active, setActive] = useState<Case | null>(null);
  const focus = active && cases.includes(active) ? active : cases[0];
  return <section className="card padded map">
    <div className="section-head"><h2>Risk vs. spend variance</h2>
      <span className="muted">Bubble area reflects 30-day exposure</span>
    </div>
    <div className="map-space">
      {[0, 25, 50, 75, 100].map(n => <span className="map-y" key={n} style={{ bottom: n + "%" }}>{n}</span>)}
      {[0, .25, .5, .75, 1].map(n => <span className="map-x" key={n} style={{ left: 100 * n + "%" }}>{percent(min + (max - min) * n, 0)}</span>)}
      {points.map(({ c, v }) => {
        const size = 14 + Math.sqrt(c.exposure / biggest) * 26;
        return <a key={c.id} className="bubble" aria-label={c.id + " " + c.name} title={c.name} href={"#case/" + c.id}
          onPointerEnter={() => setActive(c)} onFocus={() => setActive(c)}
          style={{ left: ((v - min) / (max - min) * 100) + "%", bottom: c.risk + "%", width: size, height: size, background: colors[c.verdict] }}/>;
      })}
    </div>
    <div className="map-caption">Risk score ↑ &nbsp; · &nbsp; 14-day spend variance →</div>
    {focus && <a href={"#case/" + focus.id} className="map-info">
      <b>{focus.name}</b><span>{focus.verdict}</span><span>Risk {focus.risk}/100</span><span>{amount(focus.exposure)} exposure</span><Icon name="arrow" size={16}/>
    </a>}
  </section>;
}
