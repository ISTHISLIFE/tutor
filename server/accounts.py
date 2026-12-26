"""Supabase-managed identities; browser sessions stay in HttpOnly cookies."""
from contextvars import ContextVar
from urllib.parse import urlsplit
import os
import re
import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from supabase_auth import SyncGoTrueClient
from supabase_auth.errors import AuthApiError

owner = ContextVar("tutor_owner", default="local")
router = APIRouter()


def enabled():
    return os.getenv("TUTOR_AUTH") == "supabase"


def origin():
    value = os.getenv("TUTOR_ORIGIN", "")
    parsed = urlsplit(value)
    if parsed.scheme not in ("https", "http") or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password or not parsed.netloc or (parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1")):
        raise RuntimeError("Set TUTOR_ORIGIN to the exact tutor HTTPS origin.")
    return value


def validate():
    origin()
    parsed = urlsplit(os.getenv("SUPABASE_URL", ""))
    if parsed.scheme != "https" or not parsed.netloc or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password or not os.getenv("SUPABASE_PUBLISHABLE_KEY", "").startswith("sb_publishable_"):
        raise RuntimeError("Set the shared SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY.")


def client(storage=None):
    return SyncGoTrueClient(url=os.environ["SUPABASE_URL"] + "/auth/v1", headers={"apikey": os.environ["SUPABASE_PUBLISHABLE_KEY"]},
        persist_session=storage is not None, auto_refresh_token=False, flow_type="pkce", storage=storage, storage_key="tutor-auth")


def public(user):
    return {"id": user.id, "email": user.email or ""}


def permitted(user):
    allowed = [email.strip().lower() for email in os.getenv("TUTOR_PILOT_EMAILS", "").split(",") if email.strip()]
    if allowed and (user.email or "").lower() not in allowed:
        raise HTTPException(403, "This private pilot is limited to invited accounts.")
    return user


def verified(access):
    if not isinstance(access, str) or not re.fullmatch(r"[A-Za-z0-9._~-]{1,4096}", access):
        raise HTTPException(401, "Sign in to your tutor account.")
    try:
        result = client().get_user(access)
        if not result or not result.user:
            raise HTTPException(401, "Sign in to your tutor account.")
        return permitted(result.user)
    except AuthApiError as error:
        raise HTTPException(401 if error.status in (400, 401, 403) else 503, "Sign in again, or retry if authentication is unavailable.") from None


def names():
    return ("__Host-tutor-" if origin().startswith("https:") else "tutor-")


def cookie(response, name, value="", age=0):
    response.set_cookie(names() + name, value, max_age=age, httponly=True, secure=origin().startswith("https:"), samesite="lax", path="/")


def set_session(response, session):
    cookie(response, "access", session.access_token, min(session.expires_in or 300, 86400))
    cookie(response, "refresh", session.refresh_token, 30 * 86400)


def identify(request):
    access = request.cookies.get(names() + "access")
    if not access:
        raise HTTPException(401, "Sign in to your tutor account.")
    user = verified(access)
    if request.headers.get("x-tutor-account", user.id) != user.id:
        raise HTTPException(409, "Your account changed in another window. Reload before continuing.")
    return user


def providers():
    try:
        with httpx.Client(timeout=10) as connection:
            response = connection.get(os.environ["SUPABASE_URL"] + "/auth/v1/settings", headers={"apikey": os.environ["SUPABASE_PUBLISHABLE_KEY"]})
            response.raise_for_status()
            external = response.json().get("external", {})
        return [name for name in ("google", "github") if external.get(name) is True]
    except (httpx.HTTPError, ValueError):
        return []


def same_origin(request):
    if request.headers.get("origin") != origin() or request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Origin not allowed.")


class VerifierStorage:
    def __init__(self, verifier=None):
        self.values = {"tutor-auth-code-verifier": verifier} if verifier else {}

    def get_item(self, key):
        return self.values.get(key)

    def set_item(self, key, value):
        self.values[key] = value

    def remove_item(self, key):
        self.values.pop(key, None)


@router.get("/api/auth/config")
def config():
    return {"enabled": enabled(), "providers": providers() if enabled() else []}


@router.get("/api/auth/session")
def session(request: Request):
    return {"account": public(identify(request))}


@router.post("/api/auth/session")
def refresh(request: Request):
    same_origin(request)
    token = request.cookies.get(names() + "refresh")
    if not token:
        raise HTTPException(401, "Sign in to your tutor account.")
    try:
        result = client().refresh_session(token)
        permitted(result.user)
        if request.headers.get("x-tutor-account", result.user.id) != result.user.id:
            raise HTTPException(409, "Your account changed in another window. Reload before continuing.")
        response = JSONResponse({"account": public(result.user)})
        set_session(response, result.session)
        return response
    except AuthApiError:
        raise HTTPException(401, "Sign in to your tutor account.") from None


@router.post("/api/auth/change")
async def change(request: Request):
    same_origin(request)
    if not enabled():
        raise HTTPException(404, "Accounts are not enabled.")
    if int(request.headers.get("content-length", "0")) > 4096:
        raise HTTPException(413, "Request too large.")
    raw = await request.body()
    if len(raw) > 4096:
        raise HTTPException(413, "Request too large.")
    try:
        import json
        body = json.loads(raw)
        if not isinstance(body, dict):
            raise ValueError()
    except ValueError:
        raise HTTPException(400, "Expected account details.") from None
    return await run_in_threadpool(change_sync, request, body)


def change_sync(request, body):
    action = body.get("action")
    auth = client()
    try:
        if action == "sign-out":
            access = request.cookies.get(names() + "access")
            if access:
                try:
                    auth.admin.sign_out(access, "local")
                except AuthApiError as error:
                    if error.status not in (401, 403, 404):
                        raise
            response = JSONResponse({"account": None})
            cookie(response, "access")
            cookie(response, "refresh")
            return response
        if action == "oauth":
            if body.get("provider") not in providers():
                raise HTTPException(400, "This sign-in provider is not configured yet. Use email for now.")
            storage = VerifierStorage()
            result = client(storage).sign_in_with_oauth({"provider": body["provider"], "options": {"redirect_to": origin() + "/api/auth/callback"}})
            response = JSONResponse({"url": result.url})
            cookie(response, "pkce", storage.get_item("tutor-auth-code-verifier"), 600)
            if re.fullmatch(r"[a-f0-9]{32}", str(body.get("session", ""))):
                cookie(response, "next", body["session"], 600)
            return response
        email, password = body.get("email", ""), body.get("password", "")
        if action == "sign-in" and email == "dev" and os.getenv("DEV_ACCOUNT_EMAIL") and os.getenv("DEV_ACCOUNT_PASSWORD"):
            if password != "a":
                raise HTTPException(401, "Check your sign-in details.")
            email, password = os.environ["DEV_ACCOUNT_EMAIL"], os.environ["DEV_ACCOUNT_PASSWORD"]
        if action not in ("sign-in", "sign-up") or not isinstance(email, str) or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) or len(email) > 254 or not isinstance(password, str) or not (8 if action == "sign-up" else 1) <= len(password) <= 256:
            raise HTTPException(400, "Enter an email address and a valid password (at least 8 characters for registration).")
        storage = VerifierStorage() if action == "sign-up" else None
        result = client(storage).sign_up({"email": email, "password": password, "options": {"email_redirect_to": origin() + "/api/auth/callback"}}) if action == "sign-up" else auth.sign_in_with_password({"email": email, "password": password})
        if not result.session:
            response = JSONResponse({"account": None, "confirmationRequired": True})
            verifier = storage.get_item("tutor-auth-code-verifier") if storage else None
            if verifier:
                cookie(response, "pkce", verifier, 3600)
            return response
        permitted(result.user)
        response = JSONResponse({"account": public(result.user)})
        set_session(response, result.session)
        return response
    except AuthApiError as error:
        raise HTTPException(429 if error.status == 429 else 400, "Unable to sign in or register. Check your details and email confirmation.") from None


@router.get("/api/auth/callback")
def callback(request: Request):
    sid = request.cookies.get(names() + "next", "")
    response = RedirectResponse("/?session=" + sid if re.fullmatch(r"[a-f0-9]{32}", sid) else "/", status_code=303)
    try:
        code, verifier = request.query_params.get("code"), request.cookies.get(names() + "pkce")
        token_hash = request.query_params.get("token_hash")
        if code and verifier:
            result = client().exchange_code_for_session({"auth_code": code, "code_verifier": verifier})
        elif token_hash and request.query_params.get("type") == "email":
            # Supabase email templates use RedirectTo + TokenHash; confirmation
            # happens after the learner clicks the email link.
            result = client().verify_otp({"type": "email", "token_hash": token_hash})
        else:
            raise HTTPException(400, "This sign-in link expired. Start sign-in again.")
        if not result.session:
            raise HTTPException(400, "This sign-in link expired.")
        permitted(result.user)
        set_session(response, result.session)
        cookie(response, "pkce")
        cookie(response, "next")
        return response
    except AuthApiError:
        raise HTTPException(400, "This sign-in link expired. Start sign-in again.") from None
