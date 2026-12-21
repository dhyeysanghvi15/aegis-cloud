"use client";

import { useEffect, useMemo, useReducer, useState } from "react";
import { Role, Scope, Snapshot, amount, date, metrics, num, percent, validate } from "@/lib/domain";
import { casesCSV, json } from "@/lib/export";
import { Assumptions, baseRates, optimize } from "@/lib/planner";
import { initial, transition } from "@/lib/workflow";
import { CaseTable, CaseView, Propose } from "@/components/cases";
import { Stats, Trend } from "@/components/charts";
import { Planner, PlanSpotlight } from "@/components/plan";
import { Quality, Report } from "@/components/report";
import { Reviews } from "@/components/reviews";
import { Brand, Downloads, Filter, Icon, IconKey, Title } from "@/components/ui";

const sections: Record<string, { icon: IconKey; label: string }> = {
  overview: { icon: "home", label: "Overview" },
  cases: { icon: "cases", label: "Case explorer" },
  plan: { icon: "plan", label: "Action planner" },
  reviews: { icon: "reviews", label: "Approval desk" },
  report: { icon: "report", label: "Executive report" },
  quality: { icon: "quality", label: "Data & models" },
};

function currentPage() {
  const [name, id] = location.hash.slice(1).split("/");
  if (name === "case") return { name: "cases", id };
  return { name: Object.hasOwn(sections, name) ? name : "overview", id: "" };
}

export default function Page() {
  const [data, setData] = useState<Snapshot>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    fetch(process.env.NEXT_PUBLIC_SNAPSHOT!, { signal: controller.signal }).then(response => {
      if (!response.ok) throw Error("Unable to load the local portfolio snapshot.");
      return response.json();
    }).then(result => setData(validate(result))).catch(err => {
      if (!controller.signal.aborted) setError(String(err.message));
    });
    return () => controller.abort();
  }, []);
  if (data) return <Workspace data={data}/>;
  return <main className="loading"><Brand/><p role="status">{error || "Loading the synthetic portfolio…"}</p>
    {error && <button className="btn" onClick={() => location.reload()}>Retry</button>}</main>;
}

function Workspace({ data }: { data: Snapshot }) {
  const [page, navigate] = useState(currentPage);
  const [open, setOpen] = useState(false);
  const [scope, setScope] = useState<Scope>("All");
  const [role, setRole] = useState<Role>("security");
  const [session, dispatch] = useReducer(transition, initial);
  const defaults = useMemo(() => ({ budget: data.plan.budget, capacity: data.plan.capacity, ...baseRates }), [data]);
  const [settings, update] = useState<Assumptions>(defaults);
  const item = data.cases.find(c => c.id === page.id);
  const cases = useMemo(() => data.cases.filter(c => scope === "All" || c.cloud === scope), [scope, data]);
  const m = useMemo(() => metrics(cases), [cases]);
  const plan = useMemo(() => optimize(cases, settings), [cases, settings]);
  const original = useMemo(() => optimize(cases, defaults), [cases, defaults]);
  const pending = session.proposals.filter(p => p.status === "pending").length;
  const n = page.name;
  const propose: Propose = (target, action) => {
    dispatch({ type: "propose", item: target, action });
    setRole(action.approvals[0]);
    location.hash = "reviews";
  };

  useEffect(() => {
    function handleRoute() {
      navigate(currentPage());
      setOpen(false);
      window.scrollTo(0, 0);
      document.getElementById("content")?.focus({ preventScroll: true });
    }
    function escape(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    window.addEventListener("hashchange", handleRoute);
    document.addEventListener("keydown", escape);
    return () => {
      window.removeEventListener("hashchange", handleRoute);
      document.removeEventListener("keydown", escape);
    };
  }, []);
  useEffect(() => { document.title = (item?.name || sections[n].label) + " · Aegis"; }, [item, n]);

  const impact = m.variance > 0 && m.rate > 0 && m.demand > 0
    ? amount(m.variance) + " above baseline. Unit cost accounts for " + percent(m.rate / m.variance, 0) + " of the increase."
    : "Last 14 days of spend and 30-day risk across " + cases.length + " workloads.";

  return <>
    <a href="#content" className="skip" onClick={e => {
      e.preventDefault(); document.getElementById("content")?.focus();
    }}>Skip to workspace</a>
    {open && <button aria-label="Close navigation" className="veil" onClick={() => setOpen(false)}/>}
    <aside id="navigation" className={open ? "sidebar open" : "sidebar"}>
      <div className="side-brand"><Brand/><button className="icon-btn mobile" aria-label="Close" onClick={() => setOpen(false)}><Icon name="close"/></button></div>
      <nav aria-label="Workspace pages">
        {Object.entries(sections).map(([key, pageInfo], index) => <div key={key}>
          {(index === 0 || index === 4) && <div className="nav-heading">{index ? "Insights" : "Workspace"}</div>}
          <a href={"#" + key} aria-current={key === n ? "page" : undefined} onClick={() => setOpen(false)}>
            <Icon name={pageInfo.icon} size={19}/>{pageInfo.label}
            {key === "cases" && <span>{cases.length}</span>}
            {key === "reviews" && pending > 0 && <span>{pending}</span>}
          </a>
        </div>)}
      </nav>
      <div className="side-bottom">
        <svg className="contours" viewBox="0 0 240 170" fill="none" aria-hidden="true">
          {Array.from({ length: 14 }, (_, i) => <path key={i} d={`M-40 ${135 - i * 8}C40 ${-50 + i * 8} 138 ${220 + i * 2} 285 ${-44 + i * 10}`} stroke="currentColor" opacity={.45 - i * .02}/>)}
        </svg>
        <a className="data-link" href="#quality"><span><i/>Synthetic dataset</span><small>{num(data.quality.unique)} hourly records</small></a>
        <a className="source-link" href="https://github.com/dhyeysanghvi15/aegis-cloud" target="_blank" rel="noopener">
          <Icon name="github"/>View source<Icon name="external" size={15}/>
        </a>
      </div>
    </aside>
    <div className="shell">
      <header className="mast">
        <button className="icon-btn mobile" aria-label="Menu" aria-controls="navigation" aria-expanded={open} onClick={() => setOpen(true)}><Icon name="menu" size={21}/></button>
        <Brand/>
        <div className="breadcrumb">Workspace <Icon name="right" size={14}/><b>{sections[n].label}</b>{item && <><Icon name="right" size={14}/><b>{item.id}</b></>}</div>
        <div className="dateline"><span className="demo">Simulation</span><Icon name="calendar" size={16}/>{date(data.as_of, true)}<span className="currency">USD</span></div>
      </header>
      <main tabIndex={-1} id="content">
        {item ? <CaseView item={item} session={session} propose={propose} chosen={plan.selected}/> :
          n === "overview" ? <>
            <Title title="Portfolio overview" subtitle={impact}>
              <Filter scope={scope} setScope={setScope}/>
              <Downloads options={{ "Cases CSV": () => casesCSV(cases), "Portfolio JSON": () => json("portfolio", { as_of: data.as_of, currency: data.currency, cases }), "Executive report": () => { location.hash = "report"; } }}/>
            </Title>
            <Stats m={m} cases={cases}/>
            <div className="duo"><Trend m={m}/><PlanSpotlight {...{ cases, plan, settings }}/></div>
            <CaseTable cases={cases} compact/>
          </> : n === "cases" ? <>
            <Title title="Case explorer" subtitle="Compare security evidence against unexplained spend.">
              <Filter scope={scope} setScope={setScope}/>
            </Title>
            <CaseTable cases={cases}/>
          </> : n === "reviews" ? <Reviews {...{ role, setRole, session, dispatch }} cases={data.cases}/> :
          n === "quality" ? <Quality data={data}/> : <>
            <div className="context-scope"><Filter scope={scope} setScope={setScope}/></div>
            {n === "plan" ? <Planner {...{ cases, plan, settings, update, defaults, original, propose, session }}/> :
              <Report {...{ cases, m, plan, settings }} asOf={data.as_of}/>}
          </>}
        <footer>Illustrative cloud data · Times in UTC · Local simulation only</footer>
      </main>
    </div>
  </>;
}
