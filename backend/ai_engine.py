"""Write materials with the user's own AI: an API key or a local model server.

This is the third way to get materials written, next to an agent reading
queue/ and Copy prompt / Paste reply. The prompt and the checks on the reply
are exactly the ones the paste route uses (queue_io.chat_prompt,
parse_chat_result, ...): this module only sends the prompt to a model and
returns its text.

Two wire formats cover nearly every provider:
- OpenAI-compatible chat completions: OpenAI, Google Gemini, Mistral,
  OpenRouter, Groq, and local servers (Ollama, LM Studio, llama.cpp, vLLM).
- The Anthropic Messages API.

Settings, including the API key, live in data/ai.json (gitignored). The key is
never returned to the browser in full, never exported and never logged; it is
only sent to the address the user saved.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import List, Optional, Tuple
from urllib.parse import urlparse

import http_util
from queue_io import read_json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AI_SETTINGS_PATH = os.path.join(ROOT, "data", "ai.json")

TIMEOUT = 300            # seconds: a local model on a laptop can take minutes
MAX_RESPONSE = 4_000_000  # bytes read from a provider, at most

# id, label, wire format, base URL, needs a key. No model names are hardcoded:
# they change too often. "Load models" asks the provider for its current list.
PRESETS = [
    ("openai", "OpenAI", "openai", "https://api.openai.com/v1", True),
    ("anthropic", "Anthropic", "anthropic", "https://api.anthropic.com/v1", True),
    ("gemini", "Google Gemini", "openai", "https://generativelanguage.googleapis.com/v1beta/openai", True),
    ("mistral", "Mistral", "openai", "https://api.mistral.ai/v1", True),
    ("openrouter", "OpenRouter (many models, one key)", "openai", "https://openrouter.ai/api/v1", True),
    ("groq", "Groq", "openai", "https://api.groq.com/openai/v1", True),
    ("ollama", "Ollama (local model)", "openai", "http://localhost:11434/v1", False),
    ("lmstudio", "LM Studio (local model)", "openai", "http://localhost:1234/v1", False),
    ("custom", "Other OpenAI-compatible server", "openai", "", False),
]
_PRESET = {p[0]: p for p in PRESETS}


# --- settings -------------------------------------------------------------------
def load() -> dict:
    raw = read_json(AI_SETTINGS_PATH)
    preset = raw.get("preset") if raw.get("preset") in _PRESET else ""
    return {
        "preset": preset,
        "base_url": str(raw.get("base_url") or "").strip(),
        "model": str(raw.get("model") or "").strip(),
        "api_key": str(raw.get("api_key") or "").strip(),
    }


def wire_format(settings: dict) -> str:
    p = _PRESET.get(settings.get("preset") or "")
    return p[2] if p else "openai"


def is_configured(settings: Optional[dict] = None) -> bool:
    s = settings or load()
    if not (s["preset"] and s["base_url"] and s["model"]):
        return False
    return bool(s["api_key"]) or not _PRESET[s["preset"]][4]


def public_view(settings: Optional[dict] = None) -> dict:
    """What the browser may see: everything but the key itself."""
    s = settings or load()
    key = s["api_key"]
    return {
        "preset": s["preset"], "base_url": s["base_url"], "model": s["model"],
        "has_key": bool(key), "key_hint": ("…" + key[-4:]) if len(key) >= 8 else ("set" if key else ""),
        "configured": is_configured(s),
        "presets": [{"id": i, "label": lbl, "base_url": url, "needs_key": nk} for i, lbl, _f, url, nk in PRESETS],
    }


def save(preset: str, base_url: str, model: str, api_key: Optional[str], clear_key: bool = False) -> dict:
    """Validate and store the settings. api_key None/empty keeps the saved key
    (the browser never has it to send back); clear_key removes it."""
    if preset not in _PRESET:
        raise AIError("Pick a provider.")
    base_url = (base_url or "").strip().rstrip("/") or _PRESET[preset][3]
    check_base_url(base_url)
    model = (model or "").strip()
    if len(model) > 200 or any(c.isspace() for c in model):
        raise AIError("That model name doesn't look right.")
    old = load()
    key = "" if clear_key else ((api_key or "").strip() or old["api_key"])
    if len(key) > 500 or any(c.isspace() for c in key):
        raise AIError("That API key doesn't look right.")
    data = {"preset": preset, "base_url": base_url, "model": model, "api_key": key}
    os.makedirs(os.path.dirname(AI_SETTINGS_PATH), exist_ok=True)
    tmp = AI_SETTINGS_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, AI_SETTINGS_PATH)
    return data


# --- where requests may go --------------------------------------------------------
def _is_local_host(host: str) -> bool:
    """localhost or a private-network address: a model server you run yourself."""
    if host in ("localhost",):
        return True
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, OSError):
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0].split("%", 1)[0])
        except ValueError:
            return False
        if getattr(ip, "ipv4_mapped", None):
            ip = ip.ipv4_mapped
        if not (ip.is_loopback or ip.is_private) or ip.is_link_local:
            return False
    return bool(infos)


def check_base_url(url: str) -> None:
    """https anywhere; plain http only to this machine or the local network, so
    an API key never crosses the internet unencrypted. No user:pass@ in URLs.
    Link-local addresses (cloud metadata) are never allowed."""
    try:
        u = urlparse(url)
    except ValueError:
        raise AIError("That address isn't a valid URL.")
    if u.scheme not in ("http", "https") or not u.hostname:
        raise AIError("The address must start with https:// (or http:// for a model on this computer).")
    if u.username or u.password:
        raise AIError("Put the API key in its own field, not in the address.")
    host = u.hostname.lower()
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            raise AIError("That address can't be used.")
    except ValueError:
        pass
    if u.scheme == "http" and not _is_local_host(host):
        raise AIError("Use https:// for an AI on the internet, so your key and CV are encrypted.")


# --- talking to the model ---------------------------------------------------------
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: the key must only go to the saved address."""
    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)

# --- rate limits ---------------------------------------------------------------------
# Providers limit tokens per minute (TPM) and requests per minute/day, and the
# limits differ by account and model (Groq's free gpt-oss-120b: 8K TPM, 10 RPM).
# Instead of a table that goes stale, read the provider's own headers, sent on
# every reply (Groq and OpenAI: x-ratelimit-remaining-tokens /
# x-ratelimit-reset-tokens, e.g. "7.66s" or "2m59.56s"; Anthropic:
# anthropic-ratelimit-tokens-remaining / -reset, an RFC 3339 time), and
# retry-after (seconds) on a 429. Before each request, if the remaining budget
# won't fit it, wait for the reset; on a 429, wait as told and try again.
MAX_WAIT = 75          # longest single wait for a per-minute limit, in seconds
MAX_RATE_RETRIES = 3   # 429s in a row before giving up on one request
REPLY_TOKENS = 3000    # completion budget: ~1k for the reply plus room for reasoning models
EXPECTED_REPLY = 1500  # what a job's reply really uses (Groq counts actual tokens, not the budget)
_CHARS_PER_TOKEN = 3.5

_RATE = {}  # (base_url, model) -> {"remaining": int, "reset_at": monotonic seconds}
_RATE_LOCK = threading.Lock()


class AIError(Exception):
    """A problem worth showing the user as is (never contains the API key).
    `kind` says whether waiting helps: "rate" (per-minute, try again soon),
    "quota" (daily limit or no credit), "auth", "unreachable", "config", "other"."""

    def __init__(self, message: str, kind: str = "other"):
        super().__init__(message)
        self.kind = kind


def _duration(value) -> Optional[float]:
    """Seconds from "7.66s", "2m59.56s", "1h2m3s", "500ms" or a bare "12"."""
    v = str(value or "").strip().lower()
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        pass
    m = re.fullmatch(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?!s))?(?:(\d+(?:\.\d+)?)s)?(?:(\d+(?:\.\d+)?)ms)?", v)
    if not m or not any(m.groups()):
        return None
    h, mi, s, ms = (float(x) if x else 0.0 for x in m.groups())
    return h * 3600 + mi * 60 + s + ms / 1000


def _until(rfc3339) -> Optional[float]:
    """Seconds from now until an RFC 3339 time (Anthropic's reset headers)."""
    try:
        when = datetime.fromisoformat(str(rfc3339).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())


def _rate_from_headers(headers) -> dict:
    """{"remaining": tokens left this minute, "reset": seconds until it refills,
    "retry_after": seconds} from whichever of the known headers are present."""
    if headers is None:
        return {}
    get = headers.get
    out = {}
    remaining = get("x-ratelimit-remaining-tokens") or get("anthropic-ratelimit-tokens-remaining") \
        or get("anthropic-ratelimit-input-tokens-remaining")
    if remaining is not None and str(remaining).strip().isdigit():
        out["remaining"] = int(str(remaining).strip())
    reset = _duration(get("x-ratelimit-reset-tokens")) if get("x-ratelimit-reset-tokens") else None
    if reset is None:
        a = get("anthropic-ratelimit-tokens-reset") or get("anthropic-ratelimit-input-tokens-reset")
        reset = _until(a) if a else None
    if reset is not None:
        out["reset"] = reset
    ra = _duration(get("retry-after")) if get("retry-after") else None
    if ra is not None:
        out["retry_after"] = ra
    return out


def _remember(settings: dict, info: dict) -> None:
    if "remaining" not in info:
        return
    with _RATE_LOCK:
        _RATE[(settings["base_url"], settings["model"])] = {
            "remaining": info["remaining"], "reset_at": time.monotonic() + (info.get("reset") or 60.0)}


def estimate_tokens(prompt: str) -> int:
    """What a request is likely to cost against a per-minute budget: the prompt
    plus a typical reply. Measured on Groq: a request reserving 3,000 reply
    tokens used ~300 of the budget, so the reservation isn't charged up front."""
    return int(len(prompt) / _CHARS_PER_TOKEN) + EXPECTED_REPLY


def _pace(settings: dict, need: int, on_wait=None) -> None:
    """Wait for the per-minute budget to refill if the last reply said the next
    request won't fit."""
    with _RATE_LOCK:
        st = _RATE.get((settings["base_url"], settings["model"]))
    if not st or st["remaining"] >= need:
        return
    wait = st["reset_at"] - time.monotonic()
    if wait <= 0:
        return
    _sleep(min(wait + 0.5, MAX_WAIT), on_wait)


def _sleep(seconds: float, on_wait=None) -> None:
    if on_wait:
        try:
            on_wait(seconds)
        except Exception:  # noqa: BLE001 - progress display must never break a request
            pass
    time.sleep(seconds)


def _request(settings: dict, path: str, body: Optional[dict] = None) -> dict:
    url = settings["base_url"].rstrip("/") + path
    check_base_url(url)
    headers = {"Content-Type": "application/json", "Accept": "application/json",
               "User-Agent": http_util.USER_AGENT}
    key = settings.get("api_key") or ""
    if wire_format(settings) == "anthropic":
        headers["anthropic-version"] = "2023-06-01"
        if key:
            headers["x-api-key"] = key
    elif key:
        headers["Authorization"] = "Bearer " + key
    if settings.get("preset") == "openrouter":
        headers["X-Title"] = "job cache"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    try:
        with _OPENER.open(req, timeout=TIMEOUT) as resp:
            _remember(settings, _rate_from_headers(resp.headers))
            raw = resp.read(MAX_RESPONSE + 1)
    except urllib.error.HTTPError as e:
        detail = _error_detail(e)
        info = _rate_from_headers(e.headers)
        _remember(settings, info)
        http_util.close_error(e)
        raise _status_error(e.code, detail, info)
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, socket.timeout) or "timed out" in str(reason):
            raise AIError(f"The AI didn't answer within {TIMEOUT // 60} minutes.")
        raise AIError(_explain_unreachable(settings), "unreachable")
    except (socket.timeout, TimeoutError):
        raise AIError(f"The AI didn't answer within {TIMEOUT // 60} minutes.")
    except OSError:
        raise AIError(_explain_unreachable(settings), "unreachable")
    if len(raw) > MAX_RESPONSE:
        raise AIError("The AI's reply was far too large.")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise AIError("The AI's server replied with something that isn't JSON. Check the address.")


def _error_detail(e: urllib.error.HTTPError) -> str:
    try:
        body = json.loads((e.read(20000) or b"{}").decode("utf-8", "replace"))
    except (ValueError, OSError, AttributeError):
        return ""
    err = body.get("error") if isinstance(body, dict) else None
    msg = err.get("message") if isinstance(err, dict) else (err if isinstance(err, str) else "")
    code = err.get("code") if isinstance(err, dict) else ""
    msg = str(msg or "")
    if code and str(code) not in msg:
        msg = f"{msg} [{code}]"
    return msg[:400]


# 429s that waiting a minute won't fix: daily limits and billing.
_QUOTA = re.compile(r"per day|\b(rpd|tpd)\b|insufficient_quota|exceeded your current quota|billing|"
                    r"credit|out of credits|quota exceeded", re.I)
_TRY_AGAIN = re.compile(r"try again in ((?:\d+(?:\.\d+)?[hms]+)+|\d+(?:\.\d+)?)", re.I)


def _status_error(code: int, detail: str, info: dict) -> AIError:
    tail = f" ({detail})" if detail else ""
    if code in (401, 403):
        return AIError("The provider refused the API key. Check it in Settings → Your AI." + tail, "auth")
    if code == 404:
        return AIError("The provider doesn't know that model or address. Try Load models in Settings." + tail, "config")
    if code == 429:
        wait = info.get("retry_after")
        if wait is None:
            m = _TRY_AGAIN.search(detail)
            wait = _duration(m.group(1)) if m else None
        if _QUOTA.search(detail) or (wait is not None and wait > MAX_WAIT):
            when = f" It resets in about {_human(wait)}." if wait else ""
            e = AIError("You've reached your provider's daily limit or run out of credit." + when
                        + " Try again then, pick a different model, or add credit." + tail, "quota")
        else:
            e = AIError("The provider's per-minute limit was reached." + tail, "rate")
        e.wait = wait
        return e
    if 300 <= code < 400:
        return AIError("The address redirected somewhere else; job cache doesn't follow redirects with your key.", "config")
    return AIError(f"The provider answered with an error ({code}).{tail}")


def _human(seconds: float) -> str:
    seconds = int(round(seconds))
    if seconds < 90:
        return f"{seconds} s"
    if seconds < 5400:
        return f"{round(seconds / 60)} min"
    return f"{round(seconds / 3600, 1)} h"


def _explain_unreachable(settings: dict) -> str:
    if settings.get("preset") in ("ollama", "lmstudio"):
        app = "Ollama" if settings["preset"] == "ollama" else "LM Studio's server"
        return f"Nothing is answering at {settings['base_url']}. Is {app} running?"
    return f"Couldn't reach {urlparse(settings['base_url']).hostname}. Check your connection and the address."


def _body(settings: dict, prompt: str) -> Tuple[str, dict]:
    msgs = [{"role": "user", "content": prompt}]
    if wire_format(settings) == "anthropic":
        return "/messages", {"model": settings["model"], "max_tokens": REPLY_TOKENS, "messages": msgs}
    body = {"model": settings["model"], "messages": msgs}
    if settings.get("preset") in ("openai", "groq"):
        body["max_completion_tokens"] = REPLY_TOKENS  # max_tokens is deprecated there
    else:
        body["max_tokens"] = REPLY_TOKENS  # what every other compatible server accepts
    if settings.get("preset") == "groq" and "gpt-oss" in settings["model"]:
        # Groq: gpt-oss takes low/medium/high (medium by default). A cover
        # letter doesn't need long reasoning, and reasoning tokens count
        # against the per-minute limit.
        body["reasoning_effort"] = "low"
    return "/chat/completions", body


def complete(prompt: str, settings: Optional[dict] = None, on_wait=None) -> str:
    """Send one prompt, return the model's text. Waits out per-minute rate
    limits (calling on_wait(seconds) first, for progress), up to a point."""
    s = settings or load()
    if not is_configured(s):
        raise AIError("Set up your AI first: Settings → Your AI.", "config")
    path, body = _body(s, prompt)
    need = estimate_tokens(prompt)
    for attempt in range(MAX_RATE_RETRIES + 1):
        _pace(s, need, on_wait)
        try:
            data = _request(s, path, body)
            break
        except AIError as e:
            if e.kind != "rate" or attempt == MAX_RATE_RETRIES:
                raise
            _sleep(min((getattr(e, "wait", None) or 20.0) + 0.5, MAX_WAIT), on_wait)
    if wire_format(s) == "anthropic":
        parts = data.get("content") if isinstance(data, dict) else None
        text = "".join(p.get("text", "") for p in parts or [] if isinstance(p, dict) and p.get("type") == "text")
    else:
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            text = ""
        if isinstance(text, list):  # some servers return content parts
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
    text = str(text).strip()
    if not text:
        raise AIError("The AI returned an empty reply.")
    return text


def list_models(settings: Optional[dict] = None) -> List[str]:
    """Model ids the provider offers, for the Settings picker."""
    s = settings or load()
    data = _request(s, "/models")
    items = data.get("data") if isinstance(data, dict) else None
    if items is None and isinstance(data, dict):
        items = data.get("models")  # some local servers
    ids = []
    for m in items or []:
        mid = m.get("id") or m.get("name") if isinstance(m, dict) else None
        if isinstance(mid, str) and mid:
            ids.append(mid[len("models/"):] if mid.startswith("models/") else mid)
    return sorted(set(ids))[:500]
