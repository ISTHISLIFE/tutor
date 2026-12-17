"""Runtime provider settings. Public responses deliberately omit credentials."""
import base64
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import tempfile
from threading import RLock
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field, SecretStr

LOCK = RLock()
DEFAULT_BASE = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4.1-mini"


class ProviderConnection(BaseModel):
    provider: Literal["openai", "openrouter", "ollama", "custom"] = "openai"
    protocol: Literal["chat", "responses"] = "chat"
    api_base: str = Field(min_length=1, max_length=1000)
    api_key: SecretStr | None = None  # Omitted or blank means retain the saved key.
    local_provider: bool = False
    enabled: bool = True
    clear_api_key: bool = False


class ProviderSettings(ProviderConnection):
    model: str = Field(min_length=1, max_length=200)


@dataclass(frozen=True)
class Config:
    provider: str
    api_base: str
    model: str
    api_key: str = field(repr=False)
    local_provider: bool = False
    enabled: bool = True
    source: str = "saved"
    protocol: str = "chat"


def path():
    return Path(os.getenv("TUTOR_PROVIDER_CONFIG_PATH", str(Path(__file__).resolve().parents[1] / "data" / "provider.json")))


def _dpapi(data: bytes, decrypt=False):
    """Protect a key with the current Windows account's DPAPI credentials."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]

    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    destination = Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(destination)):
        raise OSError("Windows credential protection failed")
    free = ctypes.WinDLL("kernel32").LocalFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = ctypes.c_void_p
    try:
        return ctypes.string_at(destination.data, destination.size)
    finally:
        free(ctypes.cast(destination.data, ctypes.c_void_p))


def _encode(key):
    if not key:
        return {"encoding": "empty", "value": ""}
    if os.name == "nt":
        return {"encoding": "windows-dpapi", "value": base64.b64encode(_dpapi(key.encode())).decode()}
    return {"encoding": "plain", "value": key}


def _decode(secret):
    if secret["encoding"] == "empty":
        return ""
    if secret["encoding"] == "windows-dpapi" and os.name == "nt":
        return _dpapi(base64.b64decode(secret["value"]), decrypt=True).decode()
    if secret["encoding"] == "plain":
        return secret["value"]
    raise ValueError("Unsupported credential encoding")


def _provider_name(api_base):
    if api_base == DEFAULT_BASE:
        return "openai"
    if api_base == "https://openrouter.ai/api/v1":
        return "openrouter"
    if api_base in ("http://127.0.0.1:11434/v1", "http://localhost:11434/v1"):
        return "ollama"
    return "custom"


def get_config():
    with LOCK:
        if not os.getenv("VERCEL") and path().exists():
            try:
                saved = json.loads(path().read_text(encoding="utf-8"))
                return Config(provider=saved["provider"], api_base=saved["api_base"], model=saved["model"], api_key=_decode(saved["api_key"]), local_provider=saved["local_provider"], enabled=saved["enabled"], protocol=saved.get("protocol", "chat"))
            except (OSError, ValueError, KeyError, TypeError):
                raise HTTPException(503, "Could not read saved provider settings. Check data/provider.json and the server account.")
    api_base = os.getenv("TUTOR_API_BASE", DEFAULT_BASE).strip().rstrip("/")
    return Config(provider=_provider_name(api_base), api_base=api_base, model=os.getenv("TUTOR_MODEL", DEFAULT_MODEL), api_key=os.getenv("TUTOR_API_KEY", "").strip(), local_provider=os.getenv("TUTOR_LOCAL_PROVIDER", "").lower() == "true", protocol=os.getenv("TUTOR_API_PROTOCOL", "chat"), source="environment" if any(os.getenv(name) for name in ("TUTOR_API_BASE", "TUTOR_MODEL", "TUTOR_API_KEY", "TUTOR_LOCAL_PROVIDER")) else "default")


def is_configured(config):
    return bool(config.enabled and (config.api_key or config.local_provider))


def public(config=None):
    config = config or get_config()
    return {"provider": config.provider, "protocol": config.protocol, "api_base": config.api_base, "model": config.model, "has_api_key": bool(config.api_key), "local_provider": config.local_provider, "enabled": config.enabled, "configured": is_configured(config), "source": config.source, "read_only": bool(os.getenv("VERCEL"))}


def resolve(settings, require_model=True):
    api_base = settings.api_base.strip().rstrip("/")
    for suffix in ("/chat/completions", "/responses"):
        if api_base.endswith(suffix):
            api_base = api_base.removesuffix(suffix)
    try:
        parsed = urlsplit(api_base)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or any(char.isspace() for char in api_base):
            raise ValueError()
        _ = parsed.port
    except ValueError:
        raise HTTPException(422, "Enter an HTTP or HTTPS base URL without credentials, query parameters, or fragments.")
    model = getattr(settings, "model", "").strip()
    if require_model and (not model or any(ord(char) < 32 for char in model)):
        raise HTTPException(422, "Enter a valid model name.")
    old = get_config()
    entered_key = settings.api_key.get_secret_value().strip() if settings.api_key is not None else ""
    key = entered_key or (old.api_key if not settings.clear_api_key and old.api_base == api_base else "")
    if len(key) > 4096 or any(ord(char) < 32 or ord(char) > 126 for char in key):
        raise HTTPException(422, "Enter a valid API key.")
    if (settings.enabled or not require_model) and not settings.local_provider and not key:
        raise HTTPException(422, "Enter an API key for this endpoint, or enable the no-key option for a local provider.")
    return Config(provider=settings.provider, api_base=api_base, model=model, api_key=key, local_provider=settings.local_provider, enabled=settings.enabled, protocol=settings.protocol)


def list_models(config):
    if not config.api_key and not config.local_provider:
        raise HTTPException(422, "Enter an API key to load models.")
    try:
        response = httpx.get(config.api_base + "/models", headers={"Authorization": f"Bearer {config.api_key or 'local'}"}, timeout=30)
        response.raise_for_status()
        payload = response.json()
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list):
            raise ValueError()
        models = {}
        for item in data:
            if not isinstance(item, dict):
                continue
            model_id = item.get("id")
            if not isinstance(model_id, str) or not model_id.strip() or len(model_id) > 200 or any(ord(char) < 32 for char in model_id):
                continue
            name = item.get("name")
            models[model_id] = {"id": model_id, "name": name if isinstance(name, str) and name.strip() else model_id}
        return {"models": sorted(models.values(), key=lambda item: item["id"].casefold())}
    except httpx.TimeoutException:
        raise HTTPException(504, "Loading models timed out. Try refreshing the list.")
    except httpx.HTTPStatusError as error:
        code = error.response.status_code
        if code in (401, 403):
            raise HTTPException(502, "The provider rejected the API key or its model-list permissions.")
        if code == 404:
            raise HTTPException(502, "This provider does not expose a model list at this base URL. Enter a model ID manually.")
        if code == 429:
            raise HTTPException(502, "The provider's rate limit was reached. Try refreshing the model list later.")
        raise HTTPException(502, "The provider could not return its models. Try again or enter a model ID manually.")
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Could not read the provider's model list. Enter a model ID manually.")


def save(settings):
    if os.getenv("VERCEL"):
        raise HTTPException(403, "AI settings are managed in Vercel Environment Variables. Redeploy after changing them.")
    with LOCK:
        config = resolve(settings)
        target = path()
        temporary = None
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            document = {"provider": config.provider, "protocol": config.protocol, "api_base": config.api_base, "model": config.model, "local_provider": config.local_provider, "enabled": config.enabled, "api_key": _encode(config.api_key)}
            descriptor, temporary = tempfile.mkstemp(prefix="provider-", suffix=".tmp", dir=target.parent)
            with os.fdopen(descriptor, "w", encoding="utf-8") as output:
                json.dump(document, output)
                output.flush()
                os.fsync(output.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, target)
        except (OSError, ValueError):
            raise HTTPException(503, "Could not save provider settings. Check the server's data directory permissions.")
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)
        return public(config)
