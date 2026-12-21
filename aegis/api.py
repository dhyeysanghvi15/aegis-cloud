"""Serve a frozen analysis vintage, scenario tools and the review workflow."""

import json
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

from fastapi import HTTPException, Request, Response
from prometheus_client import (
    CollectorRegistry,
    Gauge,
    Histogram,
    generate_latest,
)
from prometheus_client import Counter as Requests
from prometheus_client.exposition import CONTENT_TYPE_LATEST
from pydantic import BaseModel, ConfigDict, Field

from .planner import optimize
from .workflow import make_app


class Limits(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    budget: int = Field(6000000, ge=0, le=100000000)
    capacity: int = Field(20, ge=0, le=100)
    savings: int = Field(100, ge=0, le=250)
    risk: int = Field(100, ge=0, le=250)
    downside: int = Field(100, ge=0, le=250)


class Simulation(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    selected: list[str] = Field(max_length=12)
    trials: int = Field(10000, ge=100, le=50000)
    common_bps: int = Field(3000, ge=0, le=10000)
    seed: int = Field(41, ge=0, le=2147483647)


def serve(snapshot):
    app = make_app(snapshot)
    registry = CollectorRegistry()
    events = Requests(
        "aegis_http_requests_total", "API requests", ["method", "path", "status"], registry=registry
    )
    latency = Histogram(
        "aegis_http_request_duration_seconds",
        "API response latency",
        ["method", "path"],
        registry=registry,
    )
    counts = Gauge("aegis_cases", "Cases by severity", ["severity"], registry=registry)
    exposure = Gauge(
        "aegis_exposure_usd",
        "30-day modeled business exposure in USD",
        ["cloud"],
        registry=registry,
    )
    for level, n in Counter(c["severity"] for c in snapshot["cases"]).items():
        counts.labels(level).set(n)
    for cloud in ("AWS", "Azure"):
        cents = sum(c["exposure"] for c in snapshot["cases"] if c["cloud"] == cloud)
        exposure.labels(cloud).set(cents / 100)

    @app.middleware("http")
    async def measure(request: Request, call_next):
        start = perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            # A route template avoids client-generated metric labels.
            path = getattr(request.scope.get("route"), "path", "other")
            method = request.method if request.method in {"GET", "POST"} else "OTHER"
            events.labels(method, path, str(status)).inc()
            latency.labels(method, path).observe(perf_counter() - start)

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(generate_latest(registry), headers={"Content-Type": CONTENT_TYPE_LATEST})

    @app.post("/v1/plan")
    def plan(bounds: Limits):
        """Optimize a hypothetical portfolio. No review is started."""
        return optimize(snapshot["cases"], **bounds.model_dump())

    @app.post("/v1/stress")
    def stress(scenario: Simulation):
        """Simulate a feasible combination at the original dollar estimates."""
        from .stress import evaluate

        try:
            return evaluate(snapshot, **scenario.model_dump())
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    return app


def load_snapshot():
    path = Path(os.getenv("SNAPSHOT_PATH", "web/public/snapshot.json"))
    return json.loads(path.read_text(encoding="utf-8"))


app = serve(load_snapshot())
