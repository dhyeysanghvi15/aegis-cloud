import { Action, Case, sum } from "./domain";

export type Assumptions = {
  budget: number;
  capacity: number;
  savingsPct: number;
  riskPct: number;
  downsidePct: number;
};
export const baseRates = { savingsPct: 100, riskPct: 100, downsidePct: 100 };

function scale(cents: number, percent: number) {
  return Math.round(cents * percent / 100);
}

export function adjust(action: Action, p: Assumptions): Action {
  const savings = scale(action.savings, p.savingsPct);
  const avoided = scale(action.avoided, p.riskPct);
  const downside = scale(action.downside, p.downsidePct);
  return { ...action, savings, avoided, downside, net: savings + avoided - downside - action.cost };
}

export type Selection = { item: Case; action: Action };
type Candidate = {
  value: number;
  cost: number;
  effort: number;
  key: string;
  chosen: Selection[];
};

// The backend breaks ties by lower funding, lower effort and then sorted IDs.
// Sorting both cases and options before transitions keeps the ID key canonical.
function better(a: Candidate, b: Candidate) {
  if (a.value !== b.value) return a.value > b.value;
  if (a.cost !== b.cost) return a.cost < b.cost;
  if (a.effort !== b.effort) return a.effort < b.effort;
  return a.key < b.key;
}

export function optimize(cases: Case[], p: Assumptions) {
  const empty: Candidate = { value: 0, cost: 0, effort: 0, chosen: [], key: "" };
  let current = [empty];
  for (const item of [...cases].sort((a, b) => a.id.localeCompare(b.id))) {
    const options = item.actions.map(a => adjust(a, p))
      .filter(a => !a.blocked && a.net > 0)
      .sort((a, b) => a.id.localeCompare(b.id));
    // Multiple-choice knapsack. A transition reads only the previous case's
    // frontier. This enforces at most one action per workload.
    const next = new Map<string, Candidate>();
    function keep(candidate: Candidate) {
      const bucket = candidate.cost + "/" + candidate.effort;
      const old = next.get(bucket);
      if (!old || better(candidate, old)) next.set(bucket, candidate);
    }
    for (const prior of current) {
      keep(prior);
      for (const action of options) {
        const cost = prior.cost + action.cost;
        const effort = prior.effort + action.effort;
        if (cost > p.budget || effort > p.capacity) continue;
        keep({
          value: prior.value + action.net, cost, effort,
          key: prior.key + "/" + action.id, chosen: [...prior.chosen, { item, action }],
        });
      }
    }
    // Within each effort tier discard more expensive plans with no extra value.
    const bestAtEffort = new Map<number, number>();
    current = [...next.values()].sort((a, b) => a.cost - b.cost).filter(candidate => {
      const best = bestAtEffort.get(candidate.effort);
      if (best !== undefined && best >= candidate.value) return false;
      bestAtEffort.set(candidate.effort, candidate.value);
      return true;
    });
  }
  const best = current.reduce((a, b) => better(a, b) ? a : b, empty);
  return {
    ...best,
    selected: best.chosen.map(x => x.action.id),
    savings: sum(best.chosen, x => x.action.savings),
    avoided: sum(best.chosen, x => x.action.avoided),
    downside: sum(best.chosen, x => x.action.downside),
  };
}
export type Plan = ReturnType<typeof optimize>;
