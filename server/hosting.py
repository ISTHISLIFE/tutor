"""Private-pilot hosting boundary, separate from future per-user accounts."""
import base64
import binascii
import hmac
import os
from urllib.parse import urlsplit

from fastapi.responses import JSONResponse


def ancestors():
    values = os.getenv("TUTOR_FRAME_ANCESTORS", "").split()
    for value in values:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
            raise RuntimeError("TUTOR_FRAME_ANCESTORS must contain exact HTTPS origins without trailing slashes.")
    return values


def validate():
    ancestors()
    if os.getenv("VERCEL"):
        from . import database
        if not database.url():
            raise RuntimeError("Set TUTOR_DATABASE_URL or DATABASE_URL before deploying the tutor.")
        if len(os.getenv("TUTOR_PILOT_PASSWORD", "")) < 24:
            raise RuntimeError("Set TUTOR_PILOT_PASSWORD to a random secret of at least 24 characters.")
        if not os.getenv("TUTOR_API_KEY") and os.getenv("TUTOR_LOCAL_PROVIDER") == "true":
            raise RuntimeError("A local model endpoint cannot be used in the hosted pilot.")


def pilot_authenticated(request):
    password = os.getenv("TUTOR_PILOT_PASSWORD", "")
    if not password:
        return not os.getenv("VERCEL")
    try:
        scheme, credentials = request.headers.get("authorization", "").split(" ", 1)
        if scheme.lower() != "basic":
            return False
        user, supplied = base64.b64decode(credentials, validate=True).decode().split(":", 1)
        return hmac.compare_digest(user.encode(), os.getenv("TUTOR_PILOT_USER", "pilot").encode()) and hmac.compare_digest(supplied.encode(), password.encode())
    except (ValueError, UnicodeDecodeError, binascii.Error):
        return False


async def protect(request, call_next):
    # The bridge token only authorizes integration endpoints, never browser APIs.
    integration = request.url.path.startswith("/api/integration/")
    token = os.getenv("TUTOR_INTEGRATION_TOKEN", "")
    bridge = integration and bool(token) and hmac.compare_digest(request.headers.get("authorization", "").encode(), ("Bearer " + token).encode())
    if not bridge and not pilot_authenticated(request):
        response = JSONResponse({"detail": "Private tutor pilot: sign in with your pilot credentials."}, status_code=401,
                                headers={"WWW-Authenticate": 'Basic realm="Tutor private pilot", charset="UTF-8"'})
    elif request.method not in ("GET", "HEAD", "OPTIONS") and not bridge and request.headers.get("sec-fetch-site") == "cross-site":
        response = JSONResponse({"detail": "Cross-site changes are not allowed."}, status_code=403)
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if os.getenv("VERCEL"):
        allowed = " ".join(ancestors()) or "'none'"
        response.headers["Content-Security-Policy"] = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "font-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors " + allowed)
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response
