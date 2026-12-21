"""Deterministic synthetic cost and business activity, using integer arithmetic."""

from datetime import date, timedelta
from random import Random

END = date(2026, 12, 20)
DAYS = 120
START = END - timedelta(days=DAYS - 1)
SIZE = 12 * DAYS * 24

# Display name, team, cloud, region, service, daily baseline cost dollars,
# daily revenue dollars, incident demand, unit cost and unit revenue in basis points.
PROFILES = [
    (
        "Atlas Inference",
        "AI Platform",
        "AWS",
        "us-east-1",
        "GPU compute",
        3450,
        11700,
        10300,
        24600,
        10000,
    ),
    (
        "Beacon Checkout",
        "Commerce",
        "Azure",
        "eastus",
        "App Service",
        2110,
        9750,
        19000,
        9400,
        11000,
    ),
    (
        "Harbor Archive",
        "Data Trust",
        "AWS",
        "eu-west-1",
        "Object storage",
        1080,
        3260,
        10000,
        10050,
        10000,
    ),
    (
        "Meridian Sync",
        "Data Platform",
        "Azure",
        "westeurope",
        "Network egress",
        1780,
        5800,
        10300,
        21500,
        9900,
    ),
    (
        "Orbit Search",
        "Discovery",
        "AWS",
        "us-west-2",
        "Search cluster",
        1670,
        4600,
        9800,
        16000,
        9300,
    ),
    (
        "Juniper Batch",
        "Analytics",
        "Azure",
        "centralus",
        "Virtual machines",
        1350,
        3800,
        10200,
        17900,
        10000,
    ),
    (
        "Lumen Media",
        "Media",
        "AWS",
        "ap-south-1",
        "Content delivery",
        1450,
        4100,
        15100,
        12000,
        6900,
    ),
    (
        "Pioneer Vault",
        "Resilience",
        "Azure",
        "northeurope",
        "Backup storage",
        875,
        2370,
        10100,
        16800,
        10000,
    ),
    (
        "Echo Ledger",
        "Finance",
        "AWS",
        "us-east-2",
        "Managed database",
        2460,
        8200,
        10000,
        15000,
        10000,
    ),
    ("Cascade Jobs", "AI Platform", "Azure", "westus2", "Azure AI", 2850, 8500, 9700, 17600, 8800),
    ("Summit Auth", "Identity", "AWS", "eu-central-1", "Functions", 810, 2260, 11000, 10300, 9800),
    ("Indigo Orders", "Commerce", "Azure", "eastus2", "Kubernetes", 1800, 7300, 9900, 14900, 9800),
]


def identity(index):
    name, team, cloud, region, service, *_ = PROFILES[index]
    return dict(
        workload=f"W{index + 1:02}",
        name=name,
        team=team,
        cloud=cloud,
        account=f"{cloud.lower()}-{101 + index}",
        region=region,
        service=service,
    )


def charges():
    """Common customer activity drives both revenue and cloud demand.

    The shocks manipulate independent drivers so a larger bill need not mean
    margin erosion. The first 106 complete days are free of injected changes.
    """
    rng = Random(7122026)
    for i, profile in enumerate(PROFILES):
        info = identity(i)
        fields = {k: v for k, v in info.items() if k not in ("name", "team")}
        base, price, demand, rate, yield_bps = profile[-5:]
        for d in range(DAYS):
            day = START + timedelta(days=d)
            weekly = (99, 106, 104, 109, 112, 85, 85)[day.weekday()]
            trend = 9550 + d * (4 + i % 4)
            active = d >= DAYS - 14
            for h in range(24):
                hour = (
                    65,
                    62,
                    61,
                    60,
                    61,
                    69,
                    78,
                    92,
                    105,
                    113,
                    125,
                    129,
                    131,
                    128,
                    126,
                    125,
                    126,
                    122,
                    119,
                    116,
                    106,
                    94,
                    82,
                    75,
                )[(h + 3 * i) % 24]
                units = (base * 5 * weekly * hour * trend * rng.randint(9600, 10400)) // (
                    24 * 100 * 100 * 10000 * 10000
                )
                units = units * (demand if active else 10000) // 10000
                cost = (
                    units * 20 * rng.randint(9800, 10200) * (rate if active else 10000) // 100000000
                )
                revenue = units * price * 20 * (yield_bps if active else 10000) // (base * 10000)
                yield dict(
                    event_id=f"{info['workload']}:{day}:{h:02}",
                    **fields,
                    day=day.isoformat(),
                    hour=h,
                    cost_cents=cost,
                    revenue_cents=revenue,
                    units=units,
                )


def deliveries():
    for n, row in enumerate(charges(), 1):
        yield row
        if n % 64 == 0:
            yield row.copy()
        if n % 240 == 0:
            yield {**row, "cost_cents": -1}
