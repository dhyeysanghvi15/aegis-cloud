import { useState } from "react";
import report from "@/public/decision-report.json";
import { Case, Metrics, Snapshot, amount, byRisk, date, num, percent, signed } from "@/lib/domain";
import { Assumptions, Plan } from "@/lib/planner";
import { json } from "@/lib/export";
import { Badge, Icon, Money, Title } from "./ui";

function TailLoss() {
  const [metric, setMetric] = useState<"p95" | "worst_5pct_mean">("p95");
  const max = Math.max(...report.simulation.map(s => s.baseline[metric]));
  return <section className="card padded tail">
    <div className="section-head">
      <h2>30-day tail loss</h2>
      <div className="seg" role="group" aria-label="Tail loss metric">
        <button aria-pressed={metric === "p95"} onClick={() => setMetric("p95")}>95th percentile</button>
        <button aria-pressed={metric === "worst_5pct_mean"} onClick={() => setMetric("worst_5pct_mean")}>Worst 5% mean</button>
      </div>
    </div>
    <p>Fixed simulation for all workloads under the original {amount(report.plan.budget)} / {report.plan.capacity} engineer-day plan. Planner edits do not change these results.</p>
    <div className="legend"><span><i/>Before action</span><span><i className="projected"/>Residual loss</span></div>
    {report.simulation.map(s => <div className="comparison" key={s.common_bps}>
      <b>{percent(s.common_bps / 10000, 0)} shared shocks</b>
      <div>{[s.baseline, s.residual].map((series, i) =>
        <div className="loss" key={i} data-cents={series[metric]}>
          <div className="meter"><i style={{ width: percent(series[metric] / max, 3) }}/></div>
          <Money value={series[metric]}/>
        </div>)}</div>
      <span className="positive">{percent(1 - s.residual[metric] / s.baseline[metric])} lower</span>
    </div>)}
    <p className="footnote">Each row compares {num(report.simulation[0].trials)} paired trials. The percentage on the left is the chance that workloads in the same cloud share a shock. Actions reduce the modeled loss when an incident occurs.</p>
    <button className="text-link" onClick={() => json("decision-report", report)}><Icon name="download" size={15}/>Download simulation results</button>
  </section>;
}

export function Quality({ data }: { data: Snapshot }) {
  const q = data.quality;
  return <>
    <Title title="Data & models" subtitle="Full synthetic dataset · UTC calendar days · USD">
      <button className="btn" onClick={() => json("snapshot", data)}><Icon name="download" size={16}/>Snapshot JSON</button>
    </Title>
    <div className="stats quality-stats">
      {(["received", "unique", "duplicates", "rejected"] as const).map(key =>
        <div className="card padded" key={key}><small>{key}</small><strong>{num(q[key])}</strong></div>)}
    </div>
    <TailLoss/>
    <div className="card padded notes">
      <h2>From charges to decisions</h2>
      <p>{num(q.unique)} unique hourly records cover {data.cases.length} workloads across 120 days. Duplicate and rejected records are excluded from the analysis.</p>
      <h3>Spend and margin</h3>
      <p>The baseline uses pre-incident data to estimate expected spend during the last 14 days. Demand measures the effect of volume at the baseline unit cost. Unit cost explains the remaining variance. Cloud margin is revenue less cloud cost, divided by revenue. It excludes other operating costs.</p>
      <h3>Forecast uncertainty</h3>
      <p>The model projects the next 30 days at the current trajectory. Two historical 30-day backtests estimate error before the incident window. The daily band uses the empirical 90th percentile of absolute errors, adjusted for spend level. Portfolio ranges sum the bounds by day and workload. Joint coverage is uncalibrated.</p>
      <h3>Decision value</h3>
      <p>Risk exposure is a modeled financial scenario for the next 30 days. The optimizer treats avoided exposure and cloud savings as separate estimates. Review simulations leave historical data, forecasts and plan estimates unchanged.</p>
    </div>
    <div className="card padded">
      <h2>Backtest error by workload</h2>
      <p>Weighted absolute percentage error (WAPE) compares each model with a naive weekly repeat. Lower is better.</p>
      <div className="table-wrap"><table>
        <thead><tr><th>Workload</th><th>Model</th><th>WAPE</th><th>Naive</th></tr></thead>
        <tbody>{data.cases.map(c => <tr key={c.id}>
          <td><a href={"#case/" + c.id}>{c.name}</a></td>
          <td>{c.analysis.model}</td><td>{percent(c.analysis.wape_bps / 10000, 2)}</td>
          <td>{percent(c.analysis.naive_wape_bps / 10000, 2)}</td>
        </tr>)}</tbody>
      </table></div>
    </div>
  </>;
}

export function Report({ cases, m, plan, settings, asOf }: {
  cases: Case[]; m: Metrics; plan: Plan; settings: Assumptions; asOf: string;
}) {
  const top = [...cases].sort(byRisk).slice(0, 3);
  const scope = cases.length === 12 ? "AWS + Azure" : cases[0].cloud;
  return <>
    <Title title="Executive report" subtitle={scope + " · " + cases.length + " workloads · " + date(asOf, true)}>
      <button className="btn primary" onClick={() => window.print()}><Icon name="print" size={16}/>Print / PDF</button>
    </Title>
    <article className="card padded report">
      <div className="eyebrow">Aegis · Synthetic portfolio · USD</div>
      <h2>{plan.chosen.length ? "Allocate " + amount(plan.cost) + " across " + plan.chosen.length + " selected actions" : "No actions fit the current scenario"}</h2>
      <p>The proposed allocation uses {plan.effort} of {settings.capacity} engineer-days and {amount(plan.cost)} of the {amount(settings.budget)} budget.
        Estimated 30-day net value is <strong>{amount(plan.value, true)}</strong> after implementation costs and potential lost margin.</p>
      <div className="report-facts">
        <span>14-day spend<b>{amount(m.cost)}</b></span><span>Cloud margin<b>{percent(m.margin)}</b></span>
        <span>30-day forecast<b>{amount(m.projected)}</b></span><span>Risk exposure<b>{amount(m.exposure)}</b></span>
      </div>
      <h3>Financial drivers</h3>
      <p>Spend from {date(m.latest[0].day)} to {date(asOf)} differed from baseline by {signed(m.variance)}.
        Demand accounted for {signed(m.demand)} and unit cost for {signed(m.rate)}.
        The 30-day spend range of {amount(m.low)} to {amount(m.high)} sums daily model bounds.</p>
      <h3>Priority risks</h3>
      {top.map(c => <div className="report-risk" key={c.id}><span><a href={"#case/" + c.id}>{c.name}</a> · {c.title}</span>
        <Badge value={c.verdict}/><b>{amount(c.exposure)}</b></div>)}
      <h3>Recommended actions</h3>
      {plan.chosen.length > 0 && <div className="table-wrap"><table>
        <thead><tr><th>Action</th><th>Owner</th><th>Days</th><th>Cost</th><th>Net value</th></tr></thead>
        <tbody>{plan.chosen.map(({ item, action: a }) => <tr key={a.id}>
          <td>{a.title}</td><td>{item.team}</td><td>{a.effort}</td><td><Money value={a.cost}/></td><td><Money value={a.net}/></td>
        </tr>)}</tbody>
      </table></div>}
      <p>Expected cloud savings of {amount(plan.savings)} and avoided exposure of {amount(plan.avoided)} are offset by
        {" "}{amount(plan.downside)} in downside and {amount(plan.cost)} in one-off costs.</p>
      <p className="footnote">Assumptions relative to the original estimates · Savings {settings.savingsPct}% · Avoided exposure {settings.riskPct}% · Margin downside {settings.downsidePct}%. Estimates are illustrative. No action has been executed against a real cloud account.</p>
    </article>
  </>;
}
