import { Case, metrics } from "./domain";
import { Assumptions, Plan } from "./planner";

function save(file: string, body: string, mime: string) {
  const url = URL.createObjectURL(new Blob([body], { type: mime + ";charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = file;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function json(file: string, value: unknown) {
  save("aegis-" + file + ".json", JSON.stringify(value, null, 2), "application/json");
}

function csvCell(value: string | number) {
  if (typeof value === "number") return String(value);
  const escaped = value.replaceAll('"', '""');
  return '"' + (/^[\s]*[=+@-]/.test(escaped) ? "'" : "") + escaped + '"';
}

function csv(name: string, rows: Array<Array<string | number>>) {
  save("aegis-" + name + ".csv", rows.map(row => row.map(csvCell).join(",")).join("\r\n") + "\r\n", "text/csv");
}

export function casesCSV(cases: Case[]) {
  csv("cases", [
    ["case_id", "name", "cloud", "account", "region", "team", "severity", "risk_score", "verdict", "spend_14d_cents",
      "baseline_14d_cents", "revenue_14d_cents", "volume_effect_cents", "rate_effect_cents", "forecast_30d_cents", "exposure_30d_cents"],
    ...cases.map(c => {
      const m = metrics([c]);
      return [c.id, c.name, c.cloud, c.account, c.region, c.team, c.severity, c.risk, c.verdict, m.cost,
        m.baseline, m.revenue, m.demand, m.rate, m.projected, m.exposure];
    }),
  ]);
}

export function planCSV(plan: Plan, settings: Assumptions) {
  csv("plan", [
    ["case_id", "action_id", "title", "effort_days", "cost_cents", "savings_cents", "avoided_cents",
      "downside_cents", "net_cents", "approvals", "budget_cents", "capacity_days", "savings_pct", "risk_pct", "downside_pct"],
    ...plan.chosen.map(({ item, action: a }) => [item.id, a.id, a.title, a.effort, a.cost, a.savings, a.avoided,
      a.downside, a.net, a.approvals.join("+"), settings.budget, settings.capacity,
      settings.savingsPct, settings.riskPct, settings.downsidePct]),
  ]);
}
