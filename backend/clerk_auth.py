"""Emergent-managed Clerk auth, inert until CLERK_PUBLISHABLE_KEY/CLERK_SECRET_KEY
are set: /api/clerk/config for the frontend, the /api/__clerk production relay
(zero DNS per app), and the require_user dependency for protected routes."""

import base64
import os
from functools import lru_cache

import jwt
import requests
from fastapi import APIRouter, HTTPException, Request, Response
from requests.adapters import HTTPAdapter
from starlette.concurrency import run_in_threadpool
from urllib3.util.retry import Retry

CLERK_FRONTEND_API = "https://frontend-api.clerk.dev"
CLERK_BACKEND_API = "https://api.clerk.com/v1"
PROXY_PATH = "/api/__clerk"

_HOP_HEADERS = {
    "host", "connection", "keep-alive", "content-length", "transfer-encoding",
    "te", "trailer", "upgrade", "proxy-authorization", "proxy-authenticate",
    "content-encoding",
}

clerk_router = APIRouter(prefix="/api")
_http = requests.Session()
_retry = Retry(total=2, connect=2, read=2, status=0, backoff_factor=0.1,
               allowed_methods=frozenset({"GET", "HEAD", "OPTIONS"}))
_http.mount("https://", HTTPAdapter(pool_maxsize=40, max_retries=_retry))


def _publishable_key() -> str:
    return os.environ.get("CLERK_PUBLISHABLE_KEY", "")


def _secret_key() -> str:
    return os.environ.get("CLERK_SECRET_KEY", "")


def _is_production() -> bool:
    return _publishable_key().startswith("pk_live_")


@lru_cache(maxsize=1)
def _expected_issuer() -> str:
    key = _publishable_key()
    if not key.startswith(("pk_test_", "pk_live_")):
        raise RuntimeError("Invalid Clerk publishable key")
    encoded = key.split("_", 2)[2]
    decoded = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode("utf-8").rstrip("$")
    if not decoded or "/" in decoded:
        raise RuntimeError("Invalid Clerk issuer configuration")
    return f"https://{decoded}"


def trusted_origins() -> list[str]:
    """Explicit app origins from CORS_ORIGINS plus the platform-provided APP_URL.
    A wildcard is never trusted; it is ignored instead of crashing startup."""
    raw = [*os.environ.get("CORS_ORIGINS", "").split(","), os.environ.get("APP_URL", "")]
    origins: list[str] = []
    for origin in raw:
        origin = origin.strip().strip('"').rstrip("/")
        if origin and origin != "*" and origin.startswith(("https://", "http://")) and origin not in origins:
            origins.append(origin)
    return origins


@lru_cache(maxsize=1)
def _authorized_parties() -> frozenset[str]:
    origins = set(trusted_origins())
    if not origins:
        raise RuntimeError("No trusted application origin is configured")
    return frozenset(origins)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else ""


@clerk_router.get("/clerk/config")
def clerk_config():
    key = _publishable_key()
    return {
        "enabled": bool(key and _secret_key()),
        "publishable_key": key,
        "proxy_url": PROXY_PATH if _is_production() else "",
    }


@clerk_router.api_route("/__clerk/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def clerk_proxy(path: str, request: Request):
    if not _is_production():
        raise HTTPException(status_code=404)
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP_HEADERS}
    headers["Clerk-Proxy-Url"] = f"https://{host.split(',')[0].strip()}{PROXY_PATH}"
    headers["Clerk-Secret-Key"] = _secret_key()
    headers["X-Forwarded-For"] = _client_ip(request)
    headers["Accept-Encoding"] = "gzip"
    try:
        upstream = await run_in_threadpool(
            _http.request,
            request.method,
            f"{CLERK_FRONTEND_API}/{path}",
            params=list(request.query_params.multi_items()),
            headers=headers,
            data=await request.body(),
            allow_redirects=False,
            timeout=30,
        )
    except requests.RequestException:
        return Response(status_code=502)
    response = Response(content=upstream.content, status_code=upstream.status_code)
    raw = upstream.raw.headers
    for name in {n.lower() for n in raw} - _HOP_HEADERS:
        for value in raw.getlist(name):
            response.raw_headers.append((name.encode(), value.encode()))
    return response


@lru_cache(maxsize=1)
def _jwks_client(secret_key: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(
        f"{CLERK_BACKEND_API}/jwks",
        headers={"Authorization": f"Bearer {secret_key}", "User-Agent": "emergent-clerk-auth"},
        lifespan=3600,
        timeout=10,
    )


def _request_origin(request: Request | None) -> str | None:
    """The public origin this request was addressed to (the app's own site behind the ingress)."""
    if request is None:
        return None
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
    if not host:
        return None
    scheme = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip()
    return f"{scheme}://{host}".rstrip("/")


def _party_is_trusted(authorized_party: str, request_origin: str | None) -> bool:
    party = authorized_party.rstrip("/")
    if request_origin and party == request_origin:
        return True  # token was issued on this app's own current site (survives preview/domain changes)
    try:
        return party in _authorized_parties()
    except RuntimeError:
        return False


def verify_session_token(token: str, request_origin: str | None = None) -> dict:
    try:
        key = _jwks_client(_secret_key()).get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            key=key,
            algorithms=["RS256"],
            issuer=_expected_issuer(),
            leeway=5,
            options={"verify_aud": False, "require": ["exp", "iat", "iss", "sub", "sid"]},
        )
        authorized_party = claims.get("azp")
        if authorized_party and not _party_is_trusted(authorized_party, request_origin):
            raise jwt.InvalidTokenError("Unexpected authorized party")
        return claims
    except (jwt.PyJWTError, RuntimeError, UnicodeError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired session")


def require_user(request: Request) -> dict:
    if not _secret_key():
        raise HTTPException(status_code=503, detail="Clerk is not configured")
    auth = request.headers.get("authorization", "")
    token = auth[7:] if auth.lower().startswith("bearer ") else request.cookies.get("__session", "")
    if not token:
        raise HTTPException(status_code=401, detail="Not signed in")
    claims = verify_session_token(token, _request_origin(request))
    return {"user_id": claims["sub"], "session_id": claims.get("sid"), "claims": claims}