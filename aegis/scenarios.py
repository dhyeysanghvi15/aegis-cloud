"""Independent synthetic evidence, consequence estimates and remediation options.

Financial assumptions are reviewable inputs. They are never learned from the
outcomes they are used to estimate. No rows describe a real organization.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Option:
    title: str
    detail: str
    days: int
    expense_usd: int
    saving_bps: int
    mitigation_bps: int
    disruption_usd: int
    blocked: str | None = None


@dataclass(frozen=True)
class Scenario:
    title: str
    category: str
    summary: str
    likelihood_bps: int
    consequence_usd: int
    evidence: tuple[tuple[str, str, str], ...]
    options: tuple[Option, ...]


SCENARIOS = (
    Scenario(
        "Unapproved GPU fleet",
        "Identity drift",
        "A deployment role gained a broader grant before GPU capacity grew. Paid inference volume barely moved. Preserve the approved serving pool and isolate the unexplained jobs.",
        3200,
        310000,
        (
            (
                "CloudTrail",
                "Privilege change",
                "A deployment role gained permission outside its approved pool.",
            ),
            (
                "Inventory",
                "Unowned capacity",
                "New accelerators have no owner or matching change ticket.",
            ),
            (
                "Service meter",
                "Demand mismatch",
                "Unassigned jobs consumed GPU time without a corresponding paid request.",
            ),
        ),
        (
            Option(
                "Isolate the unowned pool",
                "Preserve job metadata, quarantine the extra pool and rotate the temporary workload grant.",
                5,
                12200,
                4950,
                8400,
                3200,
            ),
            Option(
                "Cap unassigned jobs",
                "Limit new capacity while retaining current jobs for investigation.",
                2,
                4200,
                2550,
                3200,
                900,
            ),
            Option(
                "Stop every accelerator",
                "Remove both serving and training capacity.",
                1,
                1800,
                9100,
                9000,
                121000,
                "The serving pool must retain two healthy zones.",
            ),
        ),
    ),
    Scenario(
        "Launch traffic lifts spend",
        "Demand growth",
        "A campaign drove paid orders up faster than infrastructure cost. Preserve the launch capacity and compare margin before taking action.",
        200,
        42000,
        (
            (
                "Change calendar",
                "Approved launch",
                "Commerce approved extra checkout capacity for a regional launch.",
            ),
            (
                "Order ledger",
                "Paid growth",
                "Settled order counts and billed revenue rose in the same window.",
            ),
            (
                "Azure Monitor",
                "Healthy service",
                "Checkout latency stayed within the service objective.",
            ),
        ),
        (
            Option(
                "Sample conversion daily",
                "Track revenue per request and retain autoscaling for one more cycle.",
                1,
                900,
                0,
                2000,
                0,
            ),
            Option(
                "Freeze checkout capacity",
                "Return to the earlier instance count during the live campaign.",
                1,
                1300,
                3300,
                0,
                92000,
                "Peak capacity would fall below the checkout service objective.",
            ),
        ),
    ),
    Scenario(
        "Archive access widened",
        "Data exposure",
        "Storage spend is almost unchanged. The policy and access records show an external reader on a restricted archive. No download volume has been confirmed.",
        2300,
        540000,
        (
            ("CloudTrail", "Privilege change", "A storage policy update widened the reader list."),
            (
                "Data catalog",
                "Restricted data",
                "The archive contains a restricted synthetic financial dataset.",
            ),
            (
                "Access review",
                "External access",
                "A reader outside the approved organization can access the archive.",
            ),
        ),
        (
            Option(
                "Restrict the archive",
                "Remove unapproved access, retain evidence and review affected records.",
                3,
                7900,
                0,
                9200,
                1400,
            ),
            Option(
                "Require temporary access",
                "Use a time-limited exception list pending a full access review.",
                1,
                2900,
                0,
                5200,
                800,
            ),
        ),
    ),
    Scenario(
        "Replication route drift",
        "Network cost",
        "A private route failed over to a metered path. Replication traffic increased across regions while customer demand held steady. Residency policy constrains the fix.",
        1600,
        124000,
        (
            (
                "Azure Activity",
                "Route change",
                "A new failover route moved replication off the private circuit.",
            ),
            (
                "Flow summaries",
                "Metered transfer",
                "Most new transfer volume is between known replicas.",
            ),
            (
                "Policy register",
                "Residency limit",
                "The approved failover regions are both in the EU.",
            ),
        ),
        (
            Option(
                "Restore private routing",
                "Validate the EU route and switch replication back in controlled batches.",
                4,
                8800,
                4200,
                6800,
                1800,
            ),
            Option(
                "Compress replication",
                "Reduce bytes on the metered path until the private circuit returns.",
                2,
                3700,
                1850,
                800,
                950,
            ),
            Option(
                "Move to the cheapest region",
                "Shift a replica across the residency boundary.",
                3,
                2500,
                6100,
                7200,
                500,
                "The destination falls outside the permitted region set.",
            ),
        ),
    ),
    Scenario(
        "Search retries amplify load",
        "Reliability",
        "A partial index update doubled work for a subset of queries. Search traffic stayed near baseline while retries increased and conversion fell.",
        2400,
        90000,
        (
            (
                "Release log",
                "Partial release",
                "Only part of the search fleet received the new index.",
            ),
            ("Tracing", "Retry loop", "Repeated queries cluster on the mixed-version shards."),
            (
                "Order ledger",
                "Conversion loss",
                "Search-led orders converted below the prior trend.",
            ),
        ),
        (
            Option(
                "Roll back the index",
                "Reconcile index versions, limit retries and canary the next release.",
                3,
                6400,
                3200,
                7100,
                1600,
            ),
            Option(
                "Reduce retry budget",
                "Bound retry traffic while retaining both index versions.",
                1,
                1800,
                1700,
                2900,
                2800,
            ),
        ),
    ),
    Scenario(
        "Reservation coverage expired",
        "Commitment risk",
        "A reservation ended before a migration decision. On-demand rates increased while activity stayed stable. A longer discount carries a risk of stranded spend.",
        1100,
        81000,
        (
            (
                "Cost Management",
                "Commitment ended",
                "Reserved compute coverage fell at the renewal boundary.",
            ),
            (
                "Job inventory",
                "Stable workload",
                "Scheduled batch completion volume is near trend.",
            ),
            (
                "Capacity plan",
                "Pending migration",
                "A platform move remains subject to next quarter's budget.",
            ),
        ),
        (
            Option(
                "Use a flexible bridge",
                "Move compatible jobs onto spare reserved capacity and revisit after migration review.",
                2,
                3300,
                2100,
                4400,
                0,
            ),
            Option(
                "Buy a fixed commitment",
                "Model the cheaper long-term rate for the current footprint.",
                4,
                13500,
                3900,
                500,
                2400,
            ),
        ),
    ),
    Scenario(
        "Discount erodes unit margin",
        "Business mix",
        "Demand is real, but a wholesale discount reduced revenue per stream as transfer prices rose. Cutting traffic would hurt contracted customers.",
        1800,
        73000,
        (
            (
                "Partner ledger",
                "Price change",
                "A new partner tier reduced the realized price per delivered stream.",
            ),
            ("Usage meter", "Paid growth", "Subscribers delivered more paid minutes."),
            (
                "CDN report",
                "Origin amplification",
                "Regional cache misses increased billable origin traffic.",
            ),
        ),
        (
            Option(
                "Cache partner content",
                "Apply regional cache rules and preserve contracted playback quality.",
                3,
                5400,
                2450,
                3800,
                700,
            ),
            Option(
                "Renegotiate delivery mix",
                "Cap expensive origin traffic during partner-approved windows.",
                2,
                3800,
                1650,
                5200,
                2100,
            ),
        ),
    ),
    Scenario(
        "Recovery copies proliferate",
        "Resilience",
        "Two schedules now copy the same backup set. Some copies are under a retention hold. Merge future schedules without deleting protected recovery points.",
        1200,
        170000,
        (
            (
                "Backup Center",
                "Duplicate schedule",
                "The vault has overlapping daily copy schedules.",
            ),
            ("Restore drill", "Recovery dependency", "A recent restore used the secondary copy."),
            (
                "Legal register",
                "Retention hold",
                "Existing recovery points are protected until the hold ends.",
            ),
        ),
        (
            Option(
                "Merge future schedules",
                "Stop redundant new copies after a restore test. Keep every existing protected copy.",
                3,
                5100,
                2650,
                4000,
                400,
            ),
            Option(
                "Delete old recovery points",
                "Model immediate removal of the duplicate history.",
                1,
                520,
                5900,
                0,
                0,
                "An active preservation hold protects the historical copies.",
            ),
        ),
    ),
    Scenario(
        "Ledger capacity is unexplained",
        "Evidence gap",
        "The cost meter reports more database capacity during an audit gap. Reconstruct the change history before changing the ledger's availability profile.",
        2600,
        263000,
        (
            (
                "Config inventory",
                "Capacity change",
                "The active database tier increased outside its change window.",
            ),
            ("Audit monitor", "Evidence missing", "A delivery gap overlaps the capacity change."),
            (
                "Business register",
                "Critical service",
                "Payments settlement depends on this writer.",
            ),
        ),
        (
            Option(
                "Rebuild the evidence trail",
                "Restore audit delivery and reconcile changes against the settlement calendar.",
                2,
                4500,
                0,
                2800,
                0,
            ),
            Option(
                "Downsize the writer",
                "Revert the instance class before completing the change review.",
                3,
                5900,
                3100,
                1200,
                13000,
                "No verified authorization record or failover test is available.",
            ),
        ),
    ),
    Scenario(
        "Inference fallback changes cost",
        "Model routing",
        "A fallback route sent routine tasks to the premium model. Output quality stayed flat and the credit contract caps what can be billed back.",
        1900,
        156000,
        (
            ("Model registry", "Route change", "The low-cost deployment entered a degraded state."),
            (
                "AI usage",
                "Premium fallback",
                "The premium tier received routine summarization traffic.",
            ),
            (
                "Evaluation set",
                "Quality plateau",
                "The fixed evaluation set shows no material improvement.",
            ),
        ),
        (
            Option(
                "Restore tiered routing",
                "Canary the standard deployment against the frozen evaluation set.",
                5,
                11700,
                3700,
                5400,
                2100,
            ),
            Option(
                "Cache repeated prompts",
                "Reuse only approved non-sensitive templates in the same tenant.",
                2,
                4700,
                1350,
                2200,
                350,
            ),
        ),
    ),
    Scenario(
        "Break-glass access persists",
        "Identity drift",
        "An emergency exception outlived its incident. Traffic and billing are close to plan. The remaining exposure comes from the privilege window.",
        2700,
        365000,
        (
            ("Change calendar", "Exception ended", "The approved response window has closed."),
            ("IAM review", "Privilege change", "A temporary administrator grant remains in place."),
            (
                "CloudTrail",
                "Session active",
                "An emergency session is still active after the handoff.",
            ),
        ),
        (
            Option(
                "Close emergency access",
                "Verify responder handoff, remove the exception and confirm ordinary sign-in still works.",
                2,
                4100,
                0,
                8800,
                2200,
            ),
            Option(
                "Limit the remaining grant",
                "Allow only the named recovery role until the final handoff.",
                1,
                1800,
                0,
                4600,
                950,
            ),
        ),
    ),
    Scenario(
        "Failover leaves two active regions",
        "Resilience",
        "A completed failover exercise left a second order processor running. A queue drain and duplicate-order check must precede scaling down.",
        2100,
        186000,
        (
            (
                "Azure Activity",
                "Failover complete",
                "The exercise ended and routing returned to the primary region.",
            ),
            (
                "Cluster inventory",
                "Duplicate capacity",
                "Secondary workers are still billed at full scale.",
            ),
            (
                "Queue monitor",
                "Pending orders",
                "The secondary queue still contains unsettled orders.",
            ),
        ),
        (
            Option(
                "Drain the secondary cluster",
                "Reconcile order IDs, drain the queue and restore warm standby.",
                4,
                8100,
                2900,
                8100,
                1000,
            ),
            Option(
                "Throttle secondary workers",
                "Reduce idle replicas but keep both order processors active.",
                2,
                2700,
                1600,
                2000,
                800,
            ),
            Option(
                "Stop standby immediately",
                "Remove all secondary capacity before reconciliation.",
                1,
                1400,
                3400,
                0,
                43000,
                "Unsettled orders must drain before capacity can be removed.",
            ),
        ),
    ),
)
