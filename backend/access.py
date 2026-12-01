from datetime import datetime, timedelta, timezone
from base64 import b64decode
from binascii import Error as Base64Error
from hashlib import sha256
import hmac
import ipaddress
import secrets
from time import time
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, StringConstraints

from .credentials import authenticate
from .store import USERS, connect, digest, event, role_code

router = APIRouter()
COOKIE = "harbourline_session"
SESSION_SECONDS = 8 * 3600


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class DemoLogin(Strict):
    identity: Literal["l1", "l1-south", "l2", "l2-south", "qa", "owner", "cco", "partner", "risk", "security", "privacy"]


class PasswordLogin(Strict):
    username: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


def local_only(request):
    try:
        host = request.headers["host"]
        parsed = urlsplit("//" + host)
        peer = ipaddress.ip_address(request.client.host)
        forwarded = any(name == "forwarded" or name.startswith(("x-forwarded-", "x-original-"))
                        or name in ("via", "x-real-ip", "true-client-ip", "cf-connecting-ip")
                        for name in request.headers)
        if (not peer.is_loopback or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
                or parsed.port not in {8000, 8001, 8002} or parsed.username or parsed.path
                or parsed.query or parsed.fragment or forwarded
                or len(request.headers.getlist("host")) != 1):
            raise ValueError
        origin = request.headers.get("origin")
        if origin is not None and origin != f"http://{host}":
            raise ValueError
        if request.url.path.startswith("/api/") and request.headers.get("sec-fetch-site") == "cross-site":
            raise ValueError
    except (AttributeError, KeyError, ValueError):
        raise HTTPException(403, "Loopback requests only.") from None


def request_boundary(request):
    state = request.app.state
    host = state.cloud_demo_host
    if not host or request.headers.get("host") != host:
        local_only(request)
        return
    if (not ipaddress.ip_address(request.client.host).is_loopback or len(request.headers.getlist("host")) != 1
            or request.headers.get("origin") not in (None,f"https://{host}")
            or request.headers.get("sec-fetch-site") == "cross-site"):
        raise HTTPException(403,"Request is outside the HTTPS demonstration boundary.")
    auth = request.headers.get("authorization","")
    if len(auth)<=512 and auth.lower().startswith("basic ") and len(request.headers.getlist("authorization"))==1:
        try:
            username, _, password = b64decode(auth[6:],validate=True).partition(b":")
            authorised = hmac.compare_digest(sha256(password).hexdigest(),state.cloud_demo_hash)
            if username==b"examiner" and authorised:
                request.state.cloud_demo = True
                return
        except (ValueError, Base64Error):
            pass
    raise HTTPException(401,"Assessment access password required.",
                        headers={"WWW-Authenticate":'Basic realm="Harbourline capstone", charset="UTF-8"',
                                 "Cache-Control":"no-store"})


def demo_allowed(request):
    return request.app.state.demo_enabled or getattr(request.state,"cloud_demo",False)


def cookie_name(request):
    if getattr(request.state,"cloud_demo",False):
        return "__Host-harbourline_demo"
    return COOKIE + "_live" if request.url.port == 8002 else COOKIE


def identity(request, key, csrf):
    role, name, team = USERS[key]
    state = request.app.state
    assistant = state.assistant_provider
    return {"id": key, "role": role, "name": name, "team": team, "csrf": csrf,
            "role_code": role_code(key), "gemini_configured": request.app.state.mode == "live" and request.app.state.provider is not None,
            "ai_mode": state.mode, "ai_available": state.provider is not None,
            "assistant_provider": getattr(assistant,"provider_name",None) if state.mode=="live" else None,
            "assistant_model": getattr(assistant,"model",None) if state.mode=="live" else None}


def session(request, db, *roles, mutate=False):
    token = request.cookies.get(cookie_name(request), "")
    if not token or len(token) > 100:
        raise HTTPException(401, "Sign in to open your workspace.")
    sid = digest(token)
    record = db.execute("SELECT * FROM sessions WHERE id=? AND revoked=0 AND expires>?",
                        (sid, int(time()))).fetchone()
    if not record or record["actor"] not in USERS:
        raise HTTPException(401, "This demo session has expired or was revoked.")
    if record["method"] == "legacy" or (record["method"] == "quick_demo" and not demo_allowed(request)):
        raise HTTPException(401, "Sign in to open a new session.")
    actor = record["actor"]
    if roles and role_code(actor) not in roles:
        raise HTTPException(403, "This action is outside your role scope.")
    if mutate and not hmac.compare_digest(request.headers.get("x-csrf-token", "").encode(), record["csrf"].encode()):
        raise HTTPException(403, "Invalid request token.")
    return record


def accessible(db, actor, alert):
    row = db.execute("SELECT * FROM alerts WHERE id=?", (alert,)).fetchone()
    if row:
        team = USERS[actor][2]
        if role_code(actor) == "l1" and row["assignee"] == actor and row["team"] == team:
            return row
        role = role_code(actor)
        if role in {"l2", "qa", "cco"} and (actor == "cco" or row["team"] == team):
            entitled = db.execute("SELECT 1 FROM entitlements WHERE alert=? AND actor=?", (alert, actor)).fetchone()
            review = db.execute("SELECT outcome FROM reviews WHERE alert=?", (alert,)).fetchone()
            if entitled and review and (role != "l2" or review["outcome"] == "escalate"):
                return row
    raise HTTPException(404, "Alert unavailable for this identity.")


def guard_login(request):
    since = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="milliseconds")
    with connect(request.app.state.db, write=True) as db:
        count = db.execute("SELECT COUNT(*) FROM events WHERE kind='login_attempt' AND at>=?", (since,)).fetchone()[0]
        if count >= 30:
            raise HTTPException(429, "Sign-in limit reached. Try again in a minute.")
        event(db, "login_attempt")


def establish_session(request, response, actor, method):
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with connect(request.app.state.db, write=True) as db:
        old = request.cookies.get(cookie_name(request))
        if old:
            db.execute("UPDATE sessions SET revoked=1 WHERE id=?", (digest(old),))
        db.execute("INSERT INTO sessions(id,actor,csrf,expires,method) VALUES (?,?,?,?,?)",
                   (digest(token), actor, csrf, int(time()) + SESSION_SECONDS, method))
        event(db, "signed_in", actor, detail=method)
    response.set_cookie(cookie_name(request),token,max_age=SESSION_SECONDS,httponly=True,samesite="strict",path="/",
                        secure=getattr(request.state,"cloud_demo",False))
    return identity(request, actor, csrf)


@router.post("/auth/login")
def password_login(body: PasswordLogin, request: Request, response: Response):
    guard_login(request)
    actor = authenticate(body.username, body.password)
    if actor is None:
        with connect(request.app.state.db, write=True) as db:
            event(db, "login_failed")
        raise HTTPException(401, "Username or password is incorrect.")
    return establish_session(request, response, actor, "password")


@router.get("/auth/config")
def login_config(request: Request):
    return {"demo_enabled":demo_allowed(request)}


@router.post("/auth/demo")
def demo_login(body: DemoLogin, request: Request, response: Response):
    if not demo_allowed(request):
        raise HTTPException(403, "Quick Demo Login is disabled.")
    guard_login(request)
    return establish_session(request, response, body.identity, "quick_demo")


@router.get("/me")
def me(request: Request):
    with connect(request.app.state.db) as db:
        record = session(request, db)
        return identity(request, record["actor"], record["csrf"])


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    with connect(request.app.state.db, write=True) as db:
        record = session(request, db, mutate=True)
        db.execute("UPDATE sessions SET revoked=1 WHERE id=?", (record["id"],))
        event(db, "signed_out", record["actor"])
    response.delete_cookie(cookie_name(request),httponly=True,samesite="strict",
                           secure=getattr(request.state,"cloud_demo",False))
    return {"signed_out": True}
