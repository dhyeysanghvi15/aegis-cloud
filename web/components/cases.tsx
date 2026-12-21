import { useState } from "react";
import { Action, Case, amount, byRisk, change, metrics, percent, signed, timestamp } from "@/lib/domain";
import { casesCSV, json } from "@/lib/export";
import type { Session } from "@/lib/workflow";
import { Attribution, RiskMap, Stats, Trend } from "./charts";
import { Badge, CloudMark, Downloads, Icon, Money, Roles, Title } from "./ui";

export function CaseTable({ cases, compact = false }: { cases: Case[]; compact?: boolean }) {
  const [query, setQuery] = useState("");
  const [severity, setSeverity] = useState("");
  const [decision, setDecision] = useState("");
  const [sort, setSort] = useState("risk");
  const rows = cases.filter(c =>
    (!severity || c.severity === severity) && (!decision || c.verdict === decision) &&
    [c.id, c.name, c.workload, c.title, c.account, c.service, c.team, c.category, c.region].some(s =>
      s.toLowerCase().includes(query.trim().toLowerCase()))
  ).map(c => ({ c, m: metrics([c]) })).sort((a, b) => {
    if (sort === "variance") return b.m.variance - a.m.variance;
    if (sort === "cost") return b.m.cost - a.m.cost;
    if (sort === "exposure") return b.c.exposure - a.c.exposure;
    if (sort === "margin") return a.m.margin - b.m.margin;
    return byRisk(a.c, b.c);
  });
  const filtered = rows.map(r => r.c);
  return <>
    {!compact && <RiskMap cases={filtered}/>}
    <section className="card case-table">
      <div className="section-head">
        <h2>{compact ? "Priority cases" : "Workloads"}<span className="count">{compact ? Math.min(5, filtered.length) : filtered.length}</span></h2>
        {compact ? <a className="text-link" href="#cases">View all cases<Icon name="arrow" size={15}/></a> :
          <Downloads options={{ "Filtered CSV": () => casesCSV(filtered), "Filtered JSON": () => json("cases", filtered) }}/>}
      </div>
      {!compact && <div className="filters">
        <label className="search"><Icon name="search" size={16}/><input type="search" placeholder="Search case, team or service"
          value={query} onChange={e => setQuery(e.target.value)} aria-label="Search cases"/></label>
        <select aria-label="Severity" value={severity} onChange={e => setSeverity(e.target.value)}>
          <option value="">All severities</option>{["Critical", "High", "Medium", "Low"].map(s => <option key={s}>{s}</option>)}
        </select>
        <select aria-label="Decision" value={decision} onChange={e => setDecision(e.target.value)}>
          <option value="">All decisions</option>{["Contain", "Investigate", "Optimize", "Monitor"].map(s => <option key={s}>{s}</option>)}
        </select>
        <select aria-label="Sort by" value={sort} onChange={e => setSort(e.target.value)}>
          <option value="risk">Highest risk</option><option value="exposure">Highest exposure</option>
          <option value="variance">Largest overspend</option><option value="cost">Highest cost</option>
          <option value="margin">Lowest margin</option>
        </select>
      </div>}
      {!rows.length ? <div className="empty"><p>No cases match those filters.</p>
        <button className="btn" onClick={() => { setSeverity(""); setDecision(""); setQuery(""); }}>Clear filters</button>
      </div> : <div className="table-wrap">
        <table className="case-list">
          <thead><tr><th>Workload</th><th>Cloud</th><th>Risk score</th><th>14d variance</th><th>30d exposure</th><th>Decision</th><th aria-label="Open"/></tr></thead>
          <tbody>{rows.slice(0, compact ? 5 : undefined).map(({ c, m }) =>
            <tr key={c.id} onClick={() => { location.hash = "case/" + c.id; }}>
              <td><a href={"#case/" + c.id}>{c.name}</a><small>{c.id} · {c.team}</small></td>
              <td><CloudMark cloud={c.cloud}/></td>
              <td><span className={"score " + c.severity.toLowerCase()}><i/>{c.risk}<small>{c.severity}</small></span></td>
              <td data-label="14d variance"><span className={m.variance > 0 ? "variance" : "positive"}>{signed(m.variance)}</span></td>
              <td data-label="30d exposure"><Money value={c.exposure}/></td>
              <td><Badge value={c.verdict}/></td><td><Icon name="right" size={15}/></td>
            </tr>)}</tbody>
        </table>
      </div>}
    </section>
  </>;
}

export type Propose = (item: Case, action: Action) => void;
export function ProposalButton({ item, action, session, propose }: {
  item: Case; action: Action; session: Session; propose: Propose;
}) {
  const associated = session.proposals.find(p => p.caseID === item.id &&
    (p.status === "applied" || (p.status === "pending" && p.action.id === action.id)));
  if (action.blocked) return <span className="block"><Icon name="lock" size={14}/>{action.blocked}</span>;
  if (associated) return <a className="btn" href="#reviews">{associated.status === "applied" ? "Case resolved" : "View review"}<Icon name="arrow" size={15}/></a>;
  return <button className="btn primary propose" data-action={action.id} onClick={() => propose(item, action)}>
    Propose<Icon name="arrow" size={15}/>
  </button>;
}

export function CaseView({ item, session, propose, chosen }: {
  item: Case; session: Session; propose: Propose; chosen: string[];
}) {
  const m = metrics([item]), a = item.analysis;
  return <>
    <div className="crumb"><a href="#cases"><Icon name="back" size={16}/>All cases</a><span>{item.id}</span><Badge value={item.severity}/><Badge value={item.verdict}/></div>
    <Title title={item.name} subtitle={[item.team, item.cloud, item.account, item.region, item.service].join(" · ")}>
      <Downloads options={{ "Case JSON": () => json(item.id, item), "Summary CSV": () => casesCSV([item]) }}/>
      <button className="btn primary" onClick={() => document.getElementById("options")?.scrollIntoView()}>Compare actions<Icon name="down" size={15}/></button>
    </Title>
    <article className="finding card padded">
      <div className={"risk-number " + item.severity.toLowerCase()}>{item.risk}<small>/100</small></div>
      <div><h2>{item.title}</h2><p>{item.summary}</p></div>
    </article>
    <Stats m={m} cases={[item]}/>
    <div className="duo"><Trend m={m}/><Attribution m={m}/></div>
    <div className="duo">
      <section className="card padded timeline">
        <h2>Evidence timeline</h2><p>Correlated signals · UTC</p>
        <ol>{[...item.evidence].sort((a, b) => a.at.localeCompare(b.at)).map((e, i) => <li key={i}>
          <div><strong>{e.signal}</strong><time dateTime={e.at}>{timestamp(e.at)}</time></div>
          <p>{e.detail}</p><small>{e.source}</small>
        </li>)}</ol>
      </section>
      <section className="card padded diagnostics">
        <h2>Model diagnostics</h2><p>{a.model}</p>
        <dl>
          <div><dt>Anomaly score</dt><dd>{a.anomaly_score}/100</dd></div>
          <div><dt>Unit cost change</dt><dd>{change(a.unit_cost_delta_bps / 10000)}</dd></div>
          <div><dt>Model WAPE</dt><dd>{percent(a.wape_bps / 10000, 2)}</dd></div>
          <div><dt>Naive WAPE</dt><dd>{percent(a.naive_wape_bps / 10000, 2)}</dd></div>
          <div><dt>Forecast range</dt><dd>{amount(m.low)} – {amount(m.high)}</dd></div>
        </dl>
        <p className="footnote">Weighted absolute percentage error compares historical predictions with observed spend. Lower values indicate less error.</p>
        <a className="text-link" href="#quality">View model notes<Icon name="right" size={14}/></a>
      </section>
    </div>
    <div className="section-head" id="options"><h2>Response options</h2><a className="text-link" href="#plan">Open planner<Icon name="arrow" size={14}/></a></div>
    <div className="action-cards">{item.actions.map(action => <article key={action.id} className="card padded option">
      <div className="section-head"><small>{action.id}</small>{chosen.includes(action.id) && <Badge value="Selected"/>}</div>
      <h3>{action.title}</h3><p>{action.detail}</p>
      <dl>
        <div><dt>Engineering</dt><dd>{action.effort} days</dd></div>
        {([["Cloud savings", action.savings], ["Risk avoided", action.avoided], ["One-off cost", -action.cost],
          ["Margin downside", -action.downside], ["30-day net value", action.net]] as [string, number][]).map(([key, value]) =>
          <div key={key}><dt>{key}</dt><dd><Money value={value}/></dd></div>)}
      </dl>
      <Roles roles={action.approvals}/>
      <ProposalButton item={item} action={action} propose={propose} session={session}/>
    </article>)}</div>
    <p className="footnote">Options show original estimates. The selected badge reflects your current planner assumptions.</p>
  </>;
}
