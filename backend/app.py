import argparse
from contextlib import asynccontextmanager
from decimal import Decimal, InvalidOperation
import hashlib
import os
import re
import secrets

from dotenv import dotenv_values
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

from . import access, banking, governance, investigation, workflow
from .ai import DAILY_CALL_LIMIT, Gemini, MockProvider, pricing
from .conversation_providers import Groq
from .seed import seed
from .store import MODEL, ROOT, connect, event, private_file


def local_secret(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        temporary = path.with_name(f".secret-{secrets.token_hex(8)}")
        try:
            with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as target:
                target.write(secrets.token_hex(32))
            try:
                os.link(temporary, path)
            except FileExistsError:
                pass
        finally:
            temporary.unlink(missing_ok=True)
    private_file(path)
    return bytes.fromhex(path.read_text().strip())


def create_app(db_path=None, *, provider=None, secret=None, budget=None):
    private_file(ROOT / ".env")
    config = dotenv_values(ROOT / ".env")

    def setting(key, default=""):
        return os.getenv(key, config.get(key) or default)

    site = ROOT / "frontend/dist"

    @asynccontextmanager
    async def startup(app):
        seed(app.state.db)
        banking.initialize_banking(app.state.db)
        investigation.initialize(app.state.db)
        yield

    app = FastAPI(title="Harbourline AML", docs_url=None, redoc_url=None, openapi_url=None, lifespan=startup)
    app.state.db = db_path or ROOT / ".local/harbourline.sqlite3"
    key = setting("GEMINI_API_KEY").strip()
    secondary_key = setting("GEMINI_API_KEY_SECONDARY").strip()
    mode = setting("HARBOURLINE_AI_MODE", "off").lower()
    if mode not in {"off", "mock", "live"}:
        raise ValueError("HARBOURLINE_AI_MODE must be off, mock or live.")
    environment = setting("HARBOURLINE_ENV")
    app.state.demo_enabled = setting("DEMO_MODE").lower() == "true" and environment == "local-synthetic"
    app.state.cloud_demo_host = setting("HARBOURLINE_CLOUD_DEMO_HOST").strip()
    app.state.cloud_demo_hash = setting("HARBOURLINE_CLOUD_DEMO_SHA256").strip()
    if (app.state.cloud_demo_host or app.state.cloud_demo_hash) and (
            environment!="local-synthetic" or app.state.demo_enabled
            or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+",app.state.cloud_demo_host)
            or not re.fullmatch(r"[a-f0-9]{64}",app.state.cloud_demo_hash)
            or app.state.cloud_demo_hash==hashlib.sha256(b"").hexdigest()):
        raise ValueError("Configure a valid HTTPS hostname and access digest for the synthetic cloud demo.")
    app.state.mode = "test" if provider is not None else mode
    app.state.provider = provider if provider is not None else (
        MockProvider() if mode == "mock" else
        Gemini(key, secondary_key=secondary_key) if mode == "live" and environment == "local-synthetic" and (key or secondary_key) else None)
    app.state.pricing = pricing(setting)
    primary_model = setting("HARBOURLINE_ASSISTANT_MODEL", MODEL).strip()
    fallback_model = setting("HARBOURLINE_ASSISTANT_SECONDARY_MODEL").strip()
    primary_host = setting("HARBOURLINE_ASSISTANT_PROVIDER", "gemini").lower()
    fallback_host = setting("HARBOURLINE_ASSISTANT_SECONDARY_PROVIDER", primary_host).lower()
    if mode == "live" and primary_host == "groq" and provider is None:
        # The separate evidence-pack generation contract is Gemini-specific.
        # Keep deterministic packs available without dispatching to a second provider.
        app.state.provider = None

    def assistant_transport(host, model, alternate=False):
        if host not in ("gemini", "groq"):
            raise ValueError("Unknown conversational provider.")
        if model and not re.fullmatch(r"gemini-[a-z0-9.-]{1,65}" if host == "gemini" else
                                      r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,89}", model):
            raise ValueError("Invalid conversational model identifier.")
        if not model or mode != "live" or environment != "local-synthetic":
            return None
        fallback_key = setting("HARBOURLINE_ASSISTANT_SECONDARY_API_KEY").strip()
        if host == "groq":
            primary_key = setting("GROQ_API_KEY").strip()
            groq_secondary = fallback_key or setting("GROQ_API_KEY_SECONDARY").strip()
            selected = groq_secondary if alternate else primary_key
            return Groq(
                selected or groq_secondary,
                model,
                alias="secondary" if (alternate or not primary_key) else "primary",
                secondary_key="" if alternate else groq_secondary,
            ) if (selected or groq_secondary) else None
        if alternate and fallback_key and fallback_key != key:
            return Gemini("", secondary_key=fallback_key, model=model)
        return Gemini(key, secondary_key=secondary_key, model=model) if key or secondary_key else None

    app.state.assistant_provider = provider if provider is not None else (
        MockProvider() if mode == "mock" else assistant_transport(primary_host, primary_model))
    app.state.assistant_secondary = (assistant_transport(fallback_host, fallback_model, True)
                                     if (fallback_host, fallback_model) != (primary_host, primary_model) else None)
    app.state.assistant_pricing = (pricing(lambda name, default: setting(
        name.replace("HARBOURLINE_", "HARBOURLINE_ASSISTANT_"), default))
        if primary_host != "gemini" or primary_model != MODEL else app.state.pricing)
    app.state.assistant_fallback_pricing = pricing(lambda name, default: setting(
        name.replace("HARBOURLINE_", "HARBOURLINE_ASSISTANT_SECONDARY_"), default))
    for selected, prefix in ((app.state.assistant_provider if (primary_host, primary_model) != ("gemini", MODEL) else None,
                              "HARBOURLINE_ASSISTANT_"),
                             (app.state.assistant_secondary, "HARBOURLINE_ASSISTANT_SECONDARY_")):
        if mode == "live" and selected and any(not setting(prefix + name + "_USD_PER_MILLION") for name in ("INPUT", "OUTPUT")):
            raise ValueError("Configure input and output prices for each nondefault assistant model.")
    app.state.assistant_stages = {}
    app.state.assistant_stage_rates = {}
    for stage, label in (("plan", "ORCHESTRATOR"), ("answer", "EMPLOYEE"), ("critic", "CRITIC")):
        prefix = f"HARBOURLINE_ASSISTANT_{label}_"
        host, model = setting(prefix+"PROVIDER").lower(), setting(prefix+"MODEL").strip()
        if not host and not model:
            continue
        host, model = host or primary_host, model or primary_model
        if (host, model) == (primary_host, primary_model):
            continue
        selected = assistant_transport(host, model)
        if selected is None and mode == "live":
            raise ValueError(f"Configured {label.lower()} model has no usable credential.")
        if selected is not None and mode == "live":
            if any(not setting(prefix+part+"_USD_PER_MILLION") for part in ("INPUT","OUTPUT")):
                raise ValueError(f"Configure prices for the {label.lower()} model.")
            app.state.assistant_stages[stage] = selected
            app.state.assistant_stage_rates[stage] = pricing(lambda name, default: setting(
                name.replace("HARBOURLINE_",prefix),default))
    app.state.call_limit = int(setting("HARBOURLINE_DAILY_CALL_LIMIT", str(DAILY_CALL_LIMIT)))
    if not 1 <= app.state.call_limit <= DAILY_CALL_LIMIT:
        raise ValueError("Invalid local daily request limit.")
    app.state.free_tier_declared = (
        setting("HARBOURLINE_GROQ_FREE_TIER_DEMO").lower() == "true"
        and environment == "local-synthetic"
        and mode == "live"
        and primary_host == "groq"
        and primary_model == "openai/gpt-oss-20b"
        and app.state.assistant_secondary is None
        and app.state.provider is None
        and not app.state.assistant_stages
    )
    app.state.secret = secret if secret is not None else local_secret(ROOT / ".local/signing-secret")
    try:
        raw_budget = Decimal(os.getenv("HARBOURLINE_DAILY_BUDGET_USD",
                                       config.get("HARBOURLINE_DAILY_BUDGET_USD") or "0.25"))
        if not raw_budget.is_finite() or not 0 <= raw_budget <= 100:
            raise ValueError
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("HARBOURLINE_DAILY_BUDGET_USD must be between 0 and 100.") from exc
    app.state.budget = budget if budget is not None else int(raw_budget * 1_000_000)

    @app.exception_handler(RequestValidationError)
    async def bad_input(request, error):
        return JSONResponse({"detail": "Invalid request fields or values."}, status_code=422)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        try:
            access.request_boundary(request)
            if request.method in ("POST", "PUT", "PATCH") and request.url.path.startswith("/api/"):
                if int(request.headers.get("content-length", "0")) > 8192 or request.headers.get("transfer-encoding"):
                    raise HTTPException(413, "Request exceeds the local input limit.")
            response = await call_next(request)
        except (HTTPException, ValueError) as exc:
            response = JSONResponse({"detail": exc.detail if isinstance(exc, HTTPException) else "Invalid request."},
                                    status_code=exc.status_code if isinstance(exc, HTTPException) else 400,
                                    headers=exc.headers if isinstance(exc,HTTPException) else None)
        if getattr(request.state,"cloud_demo",False):
            response.headers["Cache-Control"] = "no-store"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            if response.status_code in (403, 404, 413, 422):
                with connect(app.state.db, write=True) as db:
                    event(db, "request_denied", detail=str(response.status_code))
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if "Content-Security-Policy" not in response.headers:
            response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        return response

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    for router in (access.router, workflow.router, governance.router, banking.router, investigation.router):
        app.include_router(router, prefix="/api")
    app.mount("/assets", StaticFiles(directory=site / "assets", check_dir=False), name="assets")

    @app.get("/")
    @app.get("/login")
    def index():
        path = site / "index.html"
        if not path.exists():
            return JSONResponse({"detail": "Build the React frontend using npm run build."}, status_code=503)
        return FileResponse(path, headers={"Cache-Control": "no-store"})

    return app


def verify_groq_free_tier(db_path):
    """Run one minimal Groq check to confirm free-tier rate-limit headers (1000 RPD / 8000 TPM)."""
    import httpx
    from .conversation_providers import rate_limits
    app = create_app(db_path)
    provider = app.state.assistant_provider
    if app.state.mode != "live" or getattr(provider, "provider_name", None) != "Groq":
        raise RuntimeError("Live Groq mode is required to verify free-tier rate-limit headers.")
    seed(app.state.db)
    banking.initialize_banking(app.state.db)
    investigation.initialize(app.state.db)
    reply = httpx.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"authorization": f"Bearer {provider._key}"},
        json={"model": provider.model, **({"reasoning_effort": "low", "reasoning_format": "hidden"} if provider.gpt_oss else {}),
              "messages": [{"role": "user", "content": "ok"}], "max_completion_tokens": 16},
        timeout=15, trust_env=False,
    )
    limits = rate_limits(reply.headers)
    with connect(app.state.db, write=True) as db:
        investigation.record_provider_tier(db, "Groq", provider.model, limits)
        _, confirmed, status = investigation.free_tier_status(db, app.state)
        event(db, "provider_tier_verified", detail=status)
    return {"http_status": reply.status_code, "limits": limits, "confirmed": confirmed, "status": status}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the Harbourline local demo.")
    parser.add_argument("--port", type=int, default=8000, choices=(8000, 8001, 8002))
    parser.add_argument("--db", help="Use a separate local SQLite database for a rehearsal.")
    parser.add_argument("--verify-free-tier", action="store_true", help="Confirm Groq free-tier rate-limit headers in the selected database.")
    args = parser.parse_args()
    if args.verify_free_tier:
        print(verify_groq_free_tier(args.db))
    else:
        uvicorn.run(create_app(args.db), host="127.0.0.1", port=args.port, proxy_headers=False, access_log=False)
