// The artifact boundary mirrors aegis.snapshot. Currency inputs and optimization
// stay in integer cents. Only formatting, percentages and pixel positions use ratios.
export type Role = "finance" | "security";
export type Cloud = "AWS" | "Azure";
export type Scope = "All" | Cloud;
export type Verdict = "Contain" | "Optimize" | "Investigate" | "Monitor";
export type Action = {
  id: string;
  title: string;
  detail: string;
  cost: number;
  effort: number;
  savings: number;
  avoided: number;
  downside: number;
  net: number;
  approvals: Role[];
  blocked: string | null;
};
export type History = { day: string; cost_cents: number; revenue_cents: number; units: number };
export type Forecast = { day: string; expected: number; low: number; high: number };
export type Case = {
  id: string;
  workload: string;
  team: string;
  name: string;
  cloud: Cloud;
  account: string;
  service: string;
  region: string;
  title: string;
  category: string;
  risk: number;
  severity: "Critical" | "High" | "Medium" | "Low";
  verdict: Verdict;
  summary: string;
  exposure: number;
  evidence: Array<{ at: string; source: string; detail: string; signal: string }>;
  history: History[];
  analysis: {
    baseline: number[];
    forecast: Forecast[];
    wape_bps: number;
    naive_wape_bps: number;
    model: string;
    anomaly_score: number;
    volume_effect: number;
    rate_effect: number;
    unit_cost_delta_bps: number;
  };
  actions: Action[];
};
export type Snapshot = {
  schema: 1;
  as_of: string;
  currency: "USD";
  quality: { received: number; unique: number; duplicates: number; rejected: number };
  cases: Case[];
  plan: { budget: number; capacity: number; selected: string[]; value: number };
};

export function validate(input: Snapshot) {
  if (input.schema !== 1 || input.currency !== "USD" || !input.cases.length) {
    throw Error("Unsupported snapshot. Rebuild the USD dataset with schema 1.");
  }
  for (const c of input.cases) {
    if (c.history.length !== 120 || c.analysis.baseline.length !== 120 ||
        c.analysis.forecast.length !== 30 || c.history[119].day !== input.as_of) {
      throw Error("Incomplete time series in " + c.id);
    }
    for (const a of c.actions) {
      if (a.net !== a.savings + a.avoided - a.cost - a.downside || !a.approvals.length) {
        throw Error("Invalid action in " + c.id);
      }
    }
  }
  return input;
}

export function sum<T>(arr: T[], fn: (item: T) => number) {
  return arr.reduce((total, value) => total + fn(value), 0);
}

export function metrics(cases: Case[]) {
  const days = cases[0].history.map((row, i) => ({
    day: row.day,
    cost: sum(cases, c => c.history[i].cost_cents),
    baseline: sum(cases, c => c.analysis.baseline[i]),
    revenue: sum(cases, c => c.history[i].revenue_cents),
    units: sum(cases, c => c.history[i].units),
  }));
  const forecast = cases[0].analysis.forecast.map((row, i) => ({
    day: row.day,
    expected: sum(cases, c => c.analysis.forecast[i].expected),
    low: sum(cases, c => c.analysis.forecast[i].low),
    high: sum(cases, c => c.analysis.forecast[i].high),
  }));
  const latest = days.slice(-14);
  const cost = sum(latest, d => d.cost);
  const baseline = sum(latest, d => d.baseline);
  const revenue = sum(latest, d => d.revenue);
  const projected = sum(forecast, d => d.expected);
  const previous = sum(days.slice(-30), d => d.cost);
  return {
    days, latest, forecast, cost, baseline, revenue, projected, previous,
    variance: cost - baseline,
    margin: revenue ? (revenue - cost) / revenue : 0,
    demand: sum(cases, c => c.analysis.volume_effect),
    rate: sum(cases, c => c.analysis.rate_effect),
    exposure: sum(cases, c => c.exposure),
    low: sum(forecast, f => f.low),
    high: sum(forecast, f => f.high),
  };
}
export type Metrics = ReturnType<typeof metrics>;

const integer = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const cents = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
export const num = (n: number) => integer.format(n);
export const amount = (n: number, exact = false) =>
  (n < 0 ? "−$" : "$") + (exact ? cents : integer).format(Math.abs(n) / 100);
export const short = (n: number) => (n < 0 ? "−$" : "$") + compact.format(Math.abs(n) / 100);
export const signed = (n: number) => (n > 0 ? "+" : "") + amount(n);
export const percent = (n: number, digits = 1) => (n * 100).toFixed(digits) + "%";
export const change = (n: number) => (n > 0 ? "+" : "") + percent(n);
export const date = (day: string, year = false) => new Date(day).toLocaleDateString("en-US", {
  timeZone: "UTC", month: "short", day: "numeric", year: year ? "numeric" : undefined,
});
export const timestamp = (at: string) => new Date(at).toLocaleString("en-US", {
  timeZone: "UTC", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false,
});
export const byRisk = (a: Case, b: Case) => b.risk - a.risk || b.exposure - a.exposure || a.id.localeCompare(b.id);
