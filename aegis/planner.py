"""Exact, multiple-choice budget allocation with an engineer-day constraint."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Choice:
    value: int = 0
    cost: int = 0
    effort: int = 0
    ids: tuple[str, ...] = ()

    def order(self):
        return -self.value, self.cost, self.effort, self.ids


def optimize(cases, budget=6_000_000, capacity=20, *, savings=100, risk=100, downside=100):
    for value in (budget, capacity, savings, risk, downside):
        if type(value) is not int or value < 0:
            raise ValueError("Expected nonnegative integer limits and percentages")

    def scale(cents, pct):
        return (cents * pct + 50) // 100

    # Each transition reads the preceding layer, so mutually exclusive options
    # cannot be combined. Only nondominated spend points per effort tier survive.
    frontier = [Choice()]
    for case in sorted(cases, key=lambda c: c["id"]):
        nxt = {(s.cost, s.effort): s for s in frontier}
        for a in case["actions"]:
            value = (
                scale(a["savings"], savings)
                + scale(a["avoided"], risk)
                - scale(a["downside"], downside)
                - a["cost"]
            )
            if a["blocked"] or value <= 0:
                continue
            for state in frontier:
                cost, effort = state.cost + a["cost"], state.effort + a["effort"]
                if cost > budget or effort > capacity:
                    continue
                proposal = Choice(state.value + value, cost, effort, (*state.ids, a["id"]))
                key = cost, effort
                if key not in nxt or proposal.order() < nxt[key].order():
                    nxt[key] = proposal
        frontier = []
        best = {}
        for key in sorted(nxt):
            item = nxt[key]
            if item.value > best.get(item.effort, -1):
                best[item.effort] = item.value
                frontier.append(item)
    winner = min(frontier, key=Choice.order)
    return dict(budget=budget, capacity=capacity, selected=list(winner.ids), value=winner.value)
