import { Action, Case, amount, percent, short, signed } from "@/lib/domain";
import { json, planCSV } from "@/lib/export";
import { Assumptions, Plan, adjust, baseRates } from "@/lib/planner";
import { Session } from "@/lib/workflow";
import { ProposalButton, Propose } from "./cases";
import { Downloads, Icon, Money, Title } from "./ui";

type Allocation = { plan: Plan; settings: Assumptions; cases: Case[] };

function Gauge({ plan, settings }: Allocation) {
  const budget = plan.cost / (settings.budget || 1);
  const effort = plan.effort / (settings.capacity || 1);
  return <div className="gauge">
    <svg viewBox="0 0 120 120" aria-hidden="true">
      {[budget, effort].map((ratio, i) => <g key={i} fill="none" strokeWidth={10} transform="rotate(-90 60 60)">
        <circle cx="60" cy="60" r={53 - i * 15} stroke="#ffffff1c"/>
        {ratio > 0 && <circle cx="60" cy="60" r={53 - i * 15} pathLength="100" strokeDasharray={ratio * 100 + " 100"}
          stroke={i ? "#6be4d0" : "#ac9eff"} strokeLinecap="round"/>}
      </g>)}
    </svg>
    <div><b>{plan.selected.length}</b><span>actions</span></div>
  </div>;
}

export function PlanSpotlight(props: Allocation) {
  const { settings: p, plan } = props;
  return <section className="spotlight card">
    <h2><Icon name="spark" size={18}/>Recommended plan</h2>
    <div className="benefit">
      <span>Modeled 30-day net value</span>
      <strong data-testid="plan-value" data-cents={plan.value} title={amount(plan.value, true)}>{amount(plan.value)}</strong>
    </div>
    <div className="allocation">
      <Gauge {...props}/>
      <div className="resource">
        <span><i/>Funding</span><strong>{short(plan.cost)} <small>/ {short(p.budget)}</small></strong>
        <span><i/>Engineering</span><strong>{plan.effort} <small>/ {p.capacity} days</small></strong>
      </div>
    </div>
    <a href="#plan" className="btn">Explore action plan<Icon name="arrow" size={17}/></a>
  </section>;
}

function Control({ id, title, value, max, step, display, onChange }: {
  id: string; title: string; value: number; max: number; step: number;
  display: string; onChange: (n: number) => void;
}) {
  return <div className="control">
    <label htmlFor={id}>{title}<output htmlFor={id}>{display}</output></label>
    <input type="range" id={id} min="0" max={max} step={step} value={value}
      aria-valuetext={display} onChange={event => onChange(Number(event.target.value))}/>
  </div>;
}

export function Planner({ plan, cases, settings, update, defaults, original, propose, session }: Allocation & {
  update: (settings: Assumptions) => void;
  defaults: Assumptions;
  original: Plan;
  propose: Propose;
  session: Session;
}) {
  const set = (delta: Partial<Assumptions>) => update({ ...settings, ...delta });
  const actions = cases.flatMap(c => c.actions);
  const lookup = new Map<string, Action>(actions.map(a => [a.id, a]));
  const delta = plan.value - original.value;
  const rescaled = (Object.keys(baseRates) as (keyof typeof baseRates)[]).some(key => settings[key] !== 100);
  const blocked = actions.filter(a => a.blocked);
  const unattractive = actions.filter(a => !a.blocked && adjust(a, settings).net <= 0);
  const exportPlan = {
    assumptions: settings, actions: plan.chosen.map(c => c.action), value: plan.value,
    effort: plan.effort, cost: plan.cost, selected: plan.selected, currency: "USD", unit: "cents",
  };
  return <>
    <Title title="Action planner" subtitle={"Maximize 30-day value across " + cases.length + " workloads within your limits."}>
      <button className="btn" id="restore" onClick={() => update(defaults)}><Icon name="reset" size={15}/>Reset</button>
      <Downloads options={{ "Selected CSV": () => planCSV(plan, settings), "Plan JSON": () => json("plan", exportPlan) }}/>
    </Title>
    <div className="planner-grid">
      <section className="card padded sliders">
        <h2>Available resources</h2>
        <Control id="budget" title="One-off budget" value={settings.budget / 100} max={150000} step={100}
          display={amount(settings.budget)} onChange={n => set({ budget: n * 100 })}/>
        <Control id="capacity" title="Engineering capacity" value={settings.capacity} max={60} step={1}
          display={settings.capacity + " days"} onChange={capacity => set({ capacity })}/>
        <h3>What-if assumptions</h3>
        <p>Scale each original estimate. 100% preserves the model.</p>
        <Control id="savings" title="Cloud savings" value={settings.savingsPct} max={150} step={5}
          display={settings.savingsPct + "%"} onChange={savingsPct => set({ savingsPct })}/>
        <Control id="risk" title="Avoided exposure" value={settings.riskPct} max={150} step={5}
          display={settings.riskPct + "%"} onChange={riskPct => set({ riskPct })}/>
        <Control id="downside" title="Margin downside" value={settings.downsidePct} max={250} step={5}
          display={settings.downsidePct + "%"} onChange={downsidePct => set({ downsidePct })}/>
      </section>
      <section className="card padded return">
        <div className="section-head"><h2>Modeled net value</h2><span className="count">{plan.chosen.length} actions</span></div>
        <div className="figure" aria-live="polite" data-testid="plan-value" data-cents={plan.value}>{amount(plan.value, true)}</div>
        <p>{delta ? signed(delta) + " vs. default plan" : "Matches the default plan’s value"}</p>
        <div className="resources">
          {([["Budget", amount(plan.cost) + " / " + amount(settings.budget), plan.cost / (settings.budget || 1)],
            ["Engineering", plan.effort + " / " + settings.capacity + " days", plan.effort / (settings.capacity || 1)]] as [string, string, number][]).map(([name, text, ratio]) =>
            <div key={name}><span>{name}<b>{percent(ratio, 0)}</b></span>
              <div className="meter"><i style={{ width: ratio * 100 + "%" }}/></div><small>{text}</small>
            </div>)}
        </div>
        <dl>
          {([["Cloud savings", plan.savings], ["Avoided exposure", plan.avoided], ["One-off cost", -plan.cost],
            ["Margin downside", -plan.downside]] as [string, number][]).map(([key, v]) =>
            <div key={key}><dt>{key}</dt><dd className={v > 0 ? "positive" : ""}>{amount(v, true)}</dd></div>)}
        </dl>
        <p className="footnote">Each workload gets at most one eligible action. The optimizer omits {blocked.length} blocked options and {unattractive.length} with no positive net value.</p>
      </section>
    </div>
    <section className="card selected-list">
      <div className="section-head"><h2>Selected actions</h2><a className="text-link" href="#report">Executive report<Icon name="arrow" size={15}/></a></div>
      {rescaled && <p className="callout">The amounts below reflect this scenario. Reviews use each action’s original terms.</p>}
      {!plan.chosen.length && <div className="empty">No eligible actions fit. Increase available resources or adjust your assumptions.</div>}
      {plan.chosen.map(({ action: a, item }) =>
        <article className="selection" data-selected={a.id} key={a.id}>
          <div><a href={"#case/" + item.id}>{a.title}</a><small>{item.name} · {a.id}</small></div>
          <div><small>Cost</small><Money value={a.cost}/></div>
          <div><small>Effort</small>{a.effort} days</div>
          <div><small>Net value</small><b className="positive"><Money value={a.net}/></b></div>
          <ProposalButton item={item} action={lookup.get(a.id)!} session={session} propose={propose}/>
        </article>)}
    </section>
    <details className="card padded details">
      <summary>How the selection works</summary>
      <p>We evaluate combinations of actions with dynamic programming, retaining the best candidate at each spend and capacity point. Net value equals cloud savings plus avoided exposure less implementation cost and lost margin. Ties favor lower cost, then fewer days, then the earliest sorted list of action IDs.</p>
      <p>Blocked options stay excluded under every assumption.</p>
      <ul>{blocked.map(a => <li key={a.id}><b>{a.title}.</b> {a.blocked}</li>)}</ul>
    </details>
  </>;
}
