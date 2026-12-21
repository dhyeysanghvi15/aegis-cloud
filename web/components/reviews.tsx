import type { Dispatch } from "react";
import type { Case, Role } from "@/lib/domain";
import { json } from "@/lib/export";
import { Session, transition } from "@/lib/workflow";
import { Badge, Icon, Money, Title } from "./ui";

export function Reviews({ session, dispatch, cases, role, setRole }: {
  session: Session;
  dispatch: Dispatch<Parameters<typeof transition>[1]>;
  cases: Case[];
  role: Role;
  setRole: (value: Role) => void;
}) {
  const { hour, audit, proposals } = session;
  return <>
    <Title title="Approval desk" subtitle="Practice independent approvals with simulated identities. No cloud actions run.">
      <button className="btn" onClick={() => dispatch({ type: "advance" })}><Icon name="clock" size={15}/>+24 hours</button>
      <button className="btn" disabled={!audit.length} onClick={() => {
        if (window.confirm("Clear all simulated reviews and audit events?")) dispatch({ type: "reset" });
      }}><Icon name="reset" size={15}/>Reset</button>
    </Title>
    <section className="card padded role-bar">
      <div><h2>Review as</h2><p>Session hour {hour} · All clouds · 24-hour decision window</p></div>
      <div role="group" aria-label="Reviewer role" className="seg">
        {(["security", "finance"] as Role[]).map(r => <button key={r} data-role={r} aria-pressed={role === r}
          onClick={() => setRole(r)}><Icon name={r === "security" ? "shield" : "spend"} size={15}/>{r}</button>)}
      </div>
    </section>
    {proposals.length ? proposals.map(p => {
      const item = cases.find(c => c.id === p.caseID)!;
      const remaining = p.action.approvals.filter(r => !p.approved.includes(r));
      const pending = p.status === "pending";
      const eligible = pending && remaining.includes(role);
      return <article className="card padded proposal" key={p.id} data-proposal={p.id}>
        <div className="section-head"><a href={"#case/" + item.id}>{p.id} · {item.name}</a><Badge value={p.status}/></div>
        <h3>{p.action.title}</h3><p>{p.action.detail}</p>
        <div className="proposal-facts">
          <span>Action <b>{p.action.id}</b></span>
          <span>Cost <b><Money value={p.action.cost}/></b></span>
          <span>Effort <b>{p.action.effort} days</b></span>
          <span>Original net <b><Money value={p.action.net}/></b></span>
        </div>
        <div className="review-row">
          <div className="roles">{p.action.approvals.map(r =>
            <span className={p.approved.includes(r) ? "checked" : ""} key={r}>
              <Icon name={p.approved.includes(r) ? "check" : "clock"} size={13}/>{r}
            </span>)}
          </div>
          {eligible ? <div className="actions">
            <button className="btn danger" onClick={() => dispatch({ type: "reject", id: p.id, role })}>Reject</button>
            <button className="btn primary" onClick={() => dispatch({ type: "approve", id: p.id, role })}>Approve as {role}</button>
          </div> : pending ? <button className="btn" onClick={() => setRole(remaining[0])}>Switch to {remaining[0]}<Icon name="arrow" size={15}/></button> :
            <small>{p.status === "applied" ? "Applied in simulation only" : "Review closed"}</small>}
        </div>
      </article>;
    }) : <div className="empty card">
      <Icon name="reviews" size={32}/><h2>No proposals yet</h2>
      <p>Start in the action planner. Propose an option as the analyst, then return to review it here.</p>
      <a href="#plan" className="btn primary">Choose an action<Icon name="arrow" size={16}/></a>
    </div>}
    <section className="card audit">
      <div className="section-head"><h2>Session audit<span className="count">{audit.length}</span></h2>
        <button className="btn" disabled={!audit.length} onClick={() => json("audit", { simulation: true, ...session })}>
          <Icon name="download" size={16}/>Audit JSON
        </button>
      </div>
      {audit.length ? <ol>{[...audit].reverse().map(e =>
        <li key={e.sequence}><code>#{e.sequence} · {e.hour}h</code><b>{e.event}</b><span>{e.actor}</span><code>{e.proposal} / {e.action_id}</code></li>
      )}</ol> : <p className="padded">Review events will appear here.</p>}
    </section>
    <p className="footnote">Proposals use original action terms. One rejection closes a request. Applying an action marks pending alternatives on that workload as stale. Reloading clears this local session.</p>
  </>;
}
