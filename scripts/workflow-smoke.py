"""Submit and review a synthetic action against an isolated Aegis deployment."""

import os

import httpx


def smoke(client):
    def call(path, role=None, body=None, expected=200):
        headers = {}
        if role:
            token = os.environ[f"AEGIS_{role.upper()}_TOKEN"]
            headers = {"Authorization": f"Bearer {token}"}
        response = client.request("POST" if body else "GET", path, headers=headers, json=body)
        if response.status_code != expected:
            raise SystemExit(f"{path}: expected HTTP {expected}, got {response.status_code}")
        return response.json()

    call("/healthz")
    call("/v1/proposals", expected=401)
    snapshot = call("/v1/snapshot")
    actions = [a for case in snapshot["cases"] for a in case["actions"]]
    blocked = next((a for a in actions if a["blocked"] is not None), None)
    if blocked:
        call(
            "/v1/proposals",
            "analyst",
            {"action_id": blocked["id"], "request_id": "smoke-deny"},
            403,
        )

    # A stable key lets a second smoke check verify the original result.
    selected = set(snapshot["plan"]["selected"])
    action = max(
        (a for a in actions if a["blocked"] is None and a["net"] > 0),
        key=lambda a: (len(a["approvals"]), a["id"] in selected, a["net"]),
    )
    body = {"action_id": action["id"], "request_id": f"smoke-{action['id']}"}
    proposal = call("/v1/proposals", "analyst", body)
    review = f"/v1/proposals/{proposal['id']}/review"
    approve = {"decision": "approve"}
    call(review, "analyst", approve, 403)
    for reviewer in action["approvals"]:
        result = call(review, reviewer, approve)
    replay = call("/v1/proposals", "analyst", body)
    if (
        result != replay
        or result["status"] != "applied"
        or result["effect"]["net_cents"] != action["net"]
    ):
        raise SystemExit("Simulation did not produce the expected replayable result")

    events = call("/v1/audit", "analyst")
    applied = [e for e in events if e["event"] == "applied" and e["proposal_id"] == result["id"]]
    if len(applied) != 1:
        raise SystemExit("Expected exactly one simulated effect in the audit trail")
    print(f"PASS {action['id']}: reviewers={','.join(result['required'])}, one simulated effect")


if __name__ == "__main__":
    with httpx.Client(
        base_url=os.getenv("AEGIS_URL", "http://127.0.0.1:8080"),
        timeout=10,
        trust_env=False,
        follow_redirects=False,
    ) as client:
        smoke(client)
