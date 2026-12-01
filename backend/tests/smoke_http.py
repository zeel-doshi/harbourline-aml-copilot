from contextlib import contextmanager
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener

ROOT = Path.cwd()


@contextmanager
def running(port, db):
    args = [sys.executable, "-m", "backend.app", "--db", str(db)]
    if port != 8000:
        args += ["--port", str(port)]
    process = subprocess.Popen(args, cwd=ROOT, env={**os.environ, "GEMINI_API_KEY": "",
        "DEMO_MODE": "true", "HARBOURLINE_ENV": "local-synthetic", "HARBOURLINE_AI_MODE": "off"})
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(60):
            if process.poll() is not None:
                raise RuntimeError(f"Server exited on port {port}")
            try:
                assert request(base, "/api/health")[1] == {"status": "ok"}
                break
            except (URLError, ConnectionError):
                time.sleep(.1)
        else:
            raise RuntimeError(f"Server did not become ready on port {port}")
        yield base
    finally:
        process.terminate()
        process.wait(timeout=8)


def request(base, path, opener=None, body=None, headers=None, status=200):
    req = Request(base + path, json.dumps(body).encode() if body is not None else None,
                  headers={"Content-Type": "application/json", **(headers or {})})
    try:
        response = (opener or build_opener()).open(req, timeout=4)
    except HTTPError as exc:
        response = exc
    with response:
        assert response.status == status, (path, response.status, status)
        raw = response.read()
        return response.headers, json.loads(raw) if response.headers.get_content_type() == "application/json" else raw


def smoke(base):
    jar = build_opener(HTTPCookieProcessor(CookieJar()))

    def get(path, status=200):
        return request(base, path, jar, status=status)[1]

    def post(path, body, csrf=None, status=200):
        headers = {"Origin": base}
        if csrf:
            headers["X-CSRF-Token"] = csrf
        return request(base, path, jar, body, headers, status)[1]

    def login(role):
        user = post("/api/auth/demo", {"identity": role})
        assert user["id"] == get("/api/me")["id"] == role
        return user["csrf"]

    headers, page = request(base, "/")
    assert b"Harbourline" in page
    _, login_page = request(base, "/login", headers={"Sec-Fetch-Site": "cross-site"})
    assert login_page == page
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assets = re.findall(rb'(?:src|href)="(/assets/[^"]+)"', page)
    assert len(assets) == 2
    for asset in assets:
        _, content = request(base, asset.decode())
        assert len(content) > 1000

    get("/api/me", 401)
    credentials = {"username": "l1.north", "password": "Harbour-North-26!"}
    post("/api/auth/login", {**credentials, "password": "incorrect"}, status=401)
    csrf = post("/api/auth/login", credentials)["csrf"]
    assert get("/api/me")["gemini_configured"] is False
    assigned = get("/api/alerts")
    assert len(assigned) == 20 and assigned[0]["name"] == "Aarav Kulkarni"
    get("/api/alerts/ALT-021/evidence", 404)
    pack = get("/api/alerts/ALT-001/evidence")
    assert pack["evidence"]["case"]["name"] == assigned[0]["name"]
    assert any(fact["kind"] == "net" and fact["value"] == "101499.99" for fact in pack["evidence"]["facts"])
    fallback = post("/api/alerts/ALT-001/summary", {"pack": pack["id"]}, csrf)
    assert fallback["reason"] == "gemini_unconfigured"
    rationale = "Loopback rehearsal review of the cited synthetic extracts."
    for alert, saved, outcome in (("ALT-001", fallback, "escalate"),
                                  ("ALT-004", get("/api/alerts/ALT-004/evidence"), "close")):
        post(f"/api/alerts/{alert}/viewed", {"pack": saved["id"]}, csrf)
        post(f"/api/alerts/{alert}/review", {"pack": saved["id"], "outcome": outcome,
                                            "rationale": rationale, "confirmed": True}, csrf)
    post("/api/auth/logout", {}, csrf)
    get("/api/me", 401)
    south = post("/api/auth/login", {"username": "l1.south", "password": "Harbour-South-26!"})
    assert south["team"] == "south" and south["role_code"] == "l1"
    assert [row["id"] for row in get("/api/alerts")] == [f"ALT-{n:03}" for n in range(21, 31)]
    get("/api/alerts/ALT-001/evidence", 404)
    assert get("/api/alerts/ALT-021/evidence")["evidence"]["case"]["id"] == "ALT-021"
    login("l2")
    assert get("/api/alerts/ALT-001/evidence") == fallback
    assert get("/api/alerts/ALT-001/history")["review"]["rationale"] == rationale
    csrf = login("qa")
    saved = get("/api/alerts/ALT-004/evidence")
    post("/api/alerts/ALT-004/finding", {"pack": saved["id"], "outcome": "simulated_reopen", "rationale": rationale, "confirmed": True}, csrf)
    csrf = login("owner")
    assert get("/api/ops/usage")["calls"] == []
    assert get("/api/ops/usage")["events"]
    ver = post("/api/ops/configs", {"analyst": "Lead with the observed vendor trigger, then support it with reported transaction activity.",
                                    "critic": "Check the observed trigger and threshold against canonical facts, then check supporting context."}, csrf, 201)["version"]
    evaluation = post(f"/api/ops/configs/{ver}/evaluate", {}, csrf, 201)["evaluation"]
    act = {"reason": "Local synthetic checks completed.", "evaluation": evaluation}
    post(f"/api/ops/configs/{ver}/activate", act, csrf, 409)
    csrf = login("cco")
    assert get("/api/metrics")["alerts"] == 30
    assert get("/api/alerts/ALT-004/history")["review"]["outcome"] == "close"
    post(f"/api/ops/configs/{ver}/decision", {**act, "decision": "approve"}, csrf)
    csrf = login("owner")
    assert post(f"/api/ops/configs/{ver}/activate", act, csrf)["active"] == ver
    login("partner")
    assert get("/api/metrics")["alerts"] == 20
    for role in ("risk", "security", "privacy"):
        csrf = login(role)
        assert get("/api/oversight")
        get("/api/alerts/ALT-001/evidence", 403)
    post("/api/auth/logout", {}, csrf)
    get("/api/me", 401)
    print(f"{base}: production HTML and assets, manual L1 and scoped support identities, manual and quick sign-in, session restore/revocation, both L1 team boundaries, evidence and fallback, human review, exact L2 replay, QA, governance, scoped metrics and oversight: passed.")


with tempfile.TemporaryDirectory(prefix="harbourline-smoke-") as temp:
    with running(8000, Path(temp) / "default.sqlite3") as base:
        smoke(base)
    with running(8001, Path(temp) / "alternate.sqlite3") as base:
        assert request(base, "/api/health")[1]["status"] == "ok"
        assert request(base, "/api/auth/demo", body={"identity": "l1"})[1]["id"] == "l1"
        print("Port 8001: health and local role sign-in passed.")
