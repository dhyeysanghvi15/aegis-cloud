# Would another engineer-day help more than another $10,000?

In this synthetic portfolio the answer is yes. At the default limits the best combination leaves $13,500 unspent. Raising the spending limit to $70,000 leaves the decision unchanged. Raising the effort limit from 20 to 21 days adds **$11,128.37** in modeled 30-day value by changing which remedies fit together.

[Try the planner](https://dhyeysanghvi15.github.io/aegis-cloud/#plan) · [Inspect the generated results](decision-report.json) · [Read the assumptions](../aegis/scenarios.py)

## Start with evidence

The [classifier](../aegis/snapshot.py) joins each workload's billing window to three synthetic observations. It gives a privilege change with evidence of external access, unowned capacity or an active session priority over a healthy campaign signal. Missing evidence warrants investigation. An approved launch with paid growth, healthy service and flat or falling unit cost can stay under observation. The remaining rules account for preservation holds, pending orders, increased unit cost and the size of the anomaly.

Severity uses a separate rubric. The decision rule supplies a starting score. Exposure adds up to 17 points, unit cost increases add up to 14 and selected business signals add 10. Scores start at Low and reach Medium at 32, High at 60 and Critical at 85. The score is capped at 99. A critical label cannot establish that an incident occurred.

Example [AE-103](https://dhyeysanghvi15.github.io/aegis-cloud/#case/AE-103) costs just $47.89 above the 14-day baseline. A new external reader on a restricted archive merits containment and investigation. The grant alone says nothing about whether anyone read the data.

## Put a value on each option

The [forecast](forecast.md) estimates 30 days of spend if the latest level persists. Separately, each scenario has an assumed event likelihood and a consequence that excludes excess cloud charges. The latter covers business losses that could occur if the issue stays open. All inputs describe a fictional organization.

| Component | Calculation or input |
| --- | --- |
| Cloud savings | Forecast spend × fraction saved |
| Exposure | 30-day event probability × business loss if the event occurs |
| Avoided exposure | Exposure × fraction of severity mitigated |
| Implementation | One-time expenditure charged in full |
| Margin downside | Foregone contribution during the change |
| Net value | Cloud savings + avoided exposure − implementation − margin downside |

Amounts use USD cents. Each rate uses basis points with 10,000 representing 100%. Products round half up to a cent. The planner lets the reader independently scale savings, avoided exposure and downside by whole percentages, rounding each component before adding it. The controls illustrate sensitivity to the assumptions. Increasing avoided exposure beyond 100% increases the dollar estimate, leaving the event model itself unchanged.

For AE-101-A the model assigns a 32% chance of a $310,000 business loss. Isolating the unowned GPU pool reduces its severity by 84%, for $83,328 of avoided exposure. Adding $129,398.22 in projected savings and subtracting $12,200 of implementation and $3,200 of disruption gives **$197,326.22**. Shutting down every accelerator appears more valuable on paper. It would violate the requirement to keep two healthy serving zones, so it never enters the optimizer.

## Choose the portfolio

The [Python planner](../aegis/planner.py) and [browser planner](../web/lib/planner.ts) solve a multiple-choice knapsack problem. There are 27 options for 12 cases and six explicit policy exclusions. Each case contributes zero or one option. The sum of costs must fit the one-time budget and the sum of effort must fit available engineer-days.

For each case, the dynamic program extends only states from the previous case. It retains the best choice at each cost and effort pair, then removes states with no improvement over lower costs at that effort. This pruning is safe because all future choices are identical for those states. Ties favor lower spend, then less effort, then lexicographic action IDs. A skip transition preserves the option of doing nothing. The frontier can grow substantially as limits or catalog size increase.

The [independent check](../tests/test_decisions.py) translates the constraints into a binary mixed-integer program for SciPy's HiGHS solver. It compares objective values across 32 combinations of budget and capacity. Separate tests check ties, monotonicity, exclusivity, eligibility and totals.

| Selected option | Implementation | Days | Modeled net |
| --- | ---: | ---: | ---: |
| AE-101-A · Isolate the unowned pool | $12,200 | 5 | $197,326.22 |
| AE-103-A · Restrict the archive | $7,900 | 3 | $104,964.00 |
| AE-104-A · Restore private routing | $8,800 | 4 | $54,584.35 |
| AE-105-B · Reduce retry budget | $1,800 | 1 | $14,957.75 |
| AE-110-A · Restore tiered routing | $11,700 | 5 | $56,729.39 |
| AE-111-A · Close emergency access | $4,100 | 2 | $80,424.00 |
| **Total** | **$46,500** | **20** | **$508,985.71** |

The six changes project $248,908.91 in cloud savings. After implementation and $13,500 of margin downside, the direct benefit is **$188,908.91**. The other **$320,076.80** comes from avoided exposure. A finance team could report these components separately and track actual savings against later bills.

## Challenge the recommendation

Each row solves the problem again from scratch with the stated change to the default assumptions. The last two rows value outcomes differently, so comparing their objective values directly with the default would be misleading.

| Change | Best modeled value | What changes |
| --- | ---: | --- |
| Raise budget by $10,000 | $508,985.71 | Same six actions |
| Add one engineer-day | $520,114.08 | Cache repeated prompts instead of restoring tiered routing. Use the freed capacity and extra day to drain the secondary cluster. |
| Halve budget | $417,378.77 | Compress replication and defer tiered routing. |
| Give avoided exposure zero value | $230,546.88 | Reservation coverage and media caching replace the archive and emergency access controls. |
| Use 60% of savings, 50% of avoided exposure and 200% of downside | $237,247.13 | Drop the retry change, switch to prompt caching and drain the secondary cluster. |

An omitted action may still require escalation. The optimizer treats mandatory safeguards as exclusions on particular actions. It has no mandatory response deadline, shared labor calendar, dependency graph or guaranteed treatment for every critical case. Independent [review](workflow.md) remains necessary.

## Stress correlated losses

The [simulation](../aegis/stress.py) runs 10,000 paired trials per regime weight with seed 41. Most simply, each workload draws its own number between 0 and 9,999. An event occurs when that draw falls below the workload's likelihood in basis points. In a shared trial, workloads in each cloud use one common draw for that cloud. The two clouds have separate draws. A 30% regime weight means a 30% chance of using shared draws on a trial. It does not specify a pairwise correlation coefficient.

Each trial uses the same events before and after treatment. Selected controls reduce severity while leaving event frequency unchanged. The 95th percentile uses nearest rank. The final columns average the 500 largest losses in each distribution separately.

| Shared trials | P95 before | P95 after | Worst 5% mean before | Worst 5% mean after |
| ---: | ---: | ---: | ---: | ---: |
| 0% | $1,182,000 | $528,440 | $1,357,250 | $604,358.04 |
| 30% | $1,641,000 | $548,440 | $1,779,796 | $695,498.48 |
| 100% | $1,641,000 | $653,840 | $2,150,328 | $933,053.12 |

The 30% scenario yields a simulated mean net benefit of $510,499.26. The optimizer uses the exact marginal expectation of $508,985.71. Finite sampling accounts for the difference. Sharing shocks preserves each marginal probability but concentrates large losses. The optimizer maximizes expected value and has no separate penalty for the tail.

Savings, implementation, disruption and treatment effectiveness are fixed within each run. The default direct benefit is positive even when no event occurs. That modeling choice explains why no trial produces a negative net benefit. Real execution could miss savings targets, overrun budget or introduce a new incident. A credible pilot would estimate those distributions and measure how often reviewers overturn the rules.

## Reproduce

Run from the repository root with the [Python dependencies](../requirements-dev.txt) installed.

```bash
python -m aegis.report > /tmp/aegis-report.json
cmp /tmp/aegis-report.json docs/decision-report.json
python -m pytest -q tests/test_decisions.py
```

With the [local API](operations.md) running, compare a capacity change and a custom stress test. The stress endpoint accepts a valid selection of eligible actions at their original estimates. It checks exclusivity and identifiers. The caller controls the budget and capacity used to generate that selection.

```bash
api=http://127.0.0.1:8080/v1
curl -fsS "$api/plan" -H 'Content-Type: application/json' -d '{"capacity":21}' |
  tee /tmp/aegis-plan.json
jq '{selected, common_bps:3000, trials:10000, seed:41}' /tmp/aegis-plan.json |
  curl -fsS "$api/stress" -H 'Content-Type: application/json' --data-binary @- | jq
```
