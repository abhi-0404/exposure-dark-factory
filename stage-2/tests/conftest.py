"""Reviewer acceptance tests for Exposure stage 1, written from the spec, not the code.

Run against a started service:
    EXPOSURE_URL=http://127.0.0.1:8080 python -m pytest stage-1/tests -q
Restart checks also need the container name:
    EXPOSURE_CONTAINER=<name> (the test kills it with SIGKILL and starts it again)
Quarter checks import the challenge's world_1.py from EXPOSURE_WORLD_DIR
(default: the challenge test folder next to this repository's workspace).
"""
from __future__ import annotations

import os
import uuid

import httpx
import pytest

URL = os.environ.get("EXPOSURE_URL", "http://127.0.0.1:8080").rstrip("/")
FEED, SCANNER, OPS = "feed-tok", "scanner-tok", "ops-tok"
T1, T2 = "team1-tok", "team2-tok"
LIMIT = 1.0


def fleet_body(**over):
    body = {
        "teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
        "deployments": [
            {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
            {"deployment_id": "d2", "team_id": "t2", "criticality": 5, "windows": [1]},
            {"deployment_id": "d3", "team_id": "t1", "criticality": 1,
             "windows": [0, 1, 2, 3, 4, 5, 6]},
        ],
        "feed_token": FEED, "scanner_token": SCANNER, "ops_token": OPS,
    }
    body.update(over)
    return body


class Client:
    def __init__(self):
        self.http = httpx.Client(base_url=URL, timeout=LIMIT)

    def close(self):
        self.http.close()

    def get(self, path, token=None, params=None, timeout=LIMIT):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return self.http.get(path, headers=headers, params=params, timeout=timeout)

    def post(self, path, body=None, token=None, key="fresh", raw=None, headers=None,
             timeout=LIMIT):
        h = dict(headers or {})
        if token:
            h["Authorization"] = f"Bearer {token}"
        if key == "fresh":
            key = uuid.uuid4().hex
        if key is not None:
            h["Idempotency-Key"] = key
        if raw is not None:
            h.setdefault("Content-Type", "application/json")
            return self.http.post(path, content=raw, headers=h, timeout=timeout)
        return self.http.post(path, json=body, headers=h, timeout=timeout)

    def reset(self, body=None):
        r = self.http.post("/_test/reset", json=fleet_body() if body is None else body,
                           timeout=10)
        return r

    # shorthand for the common callers
    def release(self, package="libz", version="1.0.0", day=0, ecosystem=None, **kw):
        body = {"package": package, "version": version, "day": day}
        if ecosystem is not None:
            body["ecosystem"] = ecosystem
        return self.post("/releases", body, FEED, **kw)

    def yank(self, package="libz", version="1.0.0", day=0, ecosystem=None, **kw):
        body = {"package": package, "version": version, "day": day}
        if ecosystem is not None:
            body["ecosystem"] = ecosystem
        return self.post("/yanks", body, FEED, **kw)

    def freeze(self, deployment_id="d1", start=0, until=0, day=0, token=OPS, **kw):
        return self.post("/freezes", {"deployment_id": deployment_id, "from": start,
                                      "until": until, "day": day}, token, **kw)

    def advise(self, advisory_id="A1", package="libz", ranges=None, severity=50,
               likelihood=100, day=0, ecosystem=None, **kw):
        body = {"advisory_id": advisory_id, "package": package,
                "ranges": ranges if ranges is not None else
                [{"introduced": "1.0.0", "fixed": "1.2.0"}],
                "severity": severity, "likelihood": likelihood, "day": day}
        if ecosystem is not None:
            body["ecosystem"] = ecosystem
        return self.post("/advisories", body, FEED, **kw)

    def flag(self, advisory_id="A1", day=0, **kw):
        return self.post(f"/advisories/{advisory_id}/exploited", {"day": day}, FEED, **kw)

    def scan(self, deployment_id="d1", day=0, packages=None, **kw):
        # keys are "pkg" (no ecosystem field) or "eco/pkg"
        pk = []
        for name, v in sorted((packages or {}).items()):
            if "/" in name:
                eco, pkg = name.split("/")
                pk.append({"ecosystem": eco, "package": pkg, "version": v})
            else:
                pk.append({"package": name, "version": v})
        return self.post(f"/deployments/{deployment_id}/scans", {"day": day, "packages": pk},
                         SCANNER, **kw)

    def change(self, deployment_id="d1", day=0, token=OPS, **fields):
        return self.post(f"/deployments/{deployment_id}/changes", {"day": day, **fields},
                         token)

    def plan(self, day=0, slots=10, **kw):
        return self.post("/plans", {"day": day, "slots": slots}, OPS, **kw)

    def exposures(self, token=OPS, **params):
        return self.get("/exposures", token, params=params or None)

    def all_exposures(self, token=OPS, **params):
        r = self.exposures(token, **params)
        assert r.status_code == 200, r.text
        return r.json()["exposures"]

    def summary(self):
        r = self.get("/summary", OPS)
        assert r.status_code == 200, r.text
        return r.json()


def err(resp, status, code):
    assert resp.status_code == status, f"want {status} {code}, got {resp.status_code} {resp.text}"
    body = resp.json()
    assert isinstance(body, dict) and isinstance(body.get("error"), dict), resp.text
    assert body["error"].get("code") == code, f"want {code}, got {resp.text}"
    assert isinstance(body["error"].get("message"), str), resp.text


def ok(resp, status=200):
    assert resp.status_code == status, f"want {status}, got {resp.status_code} {resp.text}"
    return resp.json() if resp.content else None


@pytest.fixture
def api():
    c = Client()
    yield c
    c.close()


@pytest.fixture
def svc(api):
    """A service reset to the three-deployment fleet."""
    assert api.reset().status_code == 204
    return api


@pytest.fixture
def libz(svc):
    """libz 1.0.0, 1.1.0, 1.2.0, 1.10.0 released on day 0."""
    for v in ("1.0.0", "1.1.0", "1.2.0", "1.10.0"):
        ok(svc.release(version=v), 201)
    return svc
