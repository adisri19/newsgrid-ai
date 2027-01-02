"""Small Gemini REST client with JSON schema output, rate limiting, retries, and hash cache."""

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from .config import COMMITTED_LLM_CACHE_DIR, LLM_CACHE_DIR, LLM_MAX_RETRIES, LLM_RPM_LIMIT, ROOT_DIR

API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"

_LAST_CALL_TS = 0.0
_STATS = {"calls": 0, "cache_hits": 0, "prompt_tokens": 0, "output_tokens": 0}


def stats():
    """Return a copy of cumulative LLM call and token usage stats."""
    return dict(_STATS)


def reset_stats():
    """Reset cumulative LLM call and token usage stats."""
    for k in _STATS:
        _STATS[k] = 0


def _load_api_key():
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    env_path = ROOT_DIR / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if k.strip() == "GEMINI_API_KEY":
                    return v.strip().strip('"').strip("'")
    raise RuntimeError("GEMINI_API_KEY not found in environment or .env")


def cache_key(model, prompt, schema, temperature, repeat, system=""):
    payload = {
        "model": model,
        "system": system or "",
        "prompt": prompt,
        "schema": schema,
        "temperature": temperature,
        "repeat": repeat,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _throttle():
    global _LAST_CALL_TS
    min_interval = 60.0 / max(1, LLM_RPM_LIMIT)
    elapsed = time.monotonic() - _LAST_CALL_TS
    if elapsed < min_interval:
        time.sleep(min_interval - elapsed)
    _LAST_CALL_TS = time.monotonic()


def generate_json(
    prompt,
    schema,
    *,
    model,
    temperature=0.2,
    repeat=0,
    system=None,
    cache_dir=LLM_CACHE_DIR,
    offline=False,
):
    """Call Gemini with structured JSON output and cache by request hash."""
    key = cache_key(model, prompt, schema, temperature, repeat, system)
    cache_path = Path(cache_dir) / f"{key}.json"
    committed_path = COMMITTED_LLM_CACHE_DIR / f"{key}.json"
    record_dir = os.environ.get("NEWSGRID_RECORD_DIR")

    for candidate_path in (cache_path, committed_path):
        if candidate_path.exists():
            raw_text = candidate_path.read_text(encoding="utf-8")
            data = json.loads(raw_text)
            _STATS["cache_hits"] += 1
            if record_dir:
                rec_path = Path(record_dir) / f"{key}.json"
                if not rec_path.exists():
                    rec_path.parent.mkdir(parents=True, exist_ok=True)
                    rec_path.write_text(raw_text, encoding="utf-8")
            return data["response"]

    if offline or os.environ.get("NEWSGRID_OFFLINE") == "1":
        raise RuntimeError(f"Offline mode enabled and cache miss for {key[:12]}")

    api_key = _load_api_key()
    url = f"{API_ROOT}/{model}:generateContent?key={api_key}"
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": schema,
            "temperature": temperature,
        },
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}

    last_err = None
    for attempt in range(LLM_MAX_RETRIES + 1):
        _throttle()
        eff_temp = temperature if attempt == 0 else min(0.5, temperature + 0.15 * attempt)
        req_body = dict(
            body,
            generationConfig=dict(
                body["generationConfig"],
                temperature=eff_temp,
                maxOutputTokens=8192,
            ),
        )
        req = urllib.request.Request(
            url,
            data=json.dumps(req_body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            text = raw["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(text)
            usage = raw.get("usageMetadata", {})
            _STATS["calls"] += 1
            _STATS["prompt_tokens"] += usage.get("promptTokenCount", 0)
            _STATS["output_tokens"] += usage.get("candidatesTokenCount", 0)
            payload_text = json.dumps(
                {
                    "key": key,
                    "model": model,
                    "repeat": repeat,
                    "response": parsed,
                    "usage": usage,
                },
                indent=2,
                ensure_ascii=False,
            )
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache_path.with_suffix(".tmp")
            tmp.write_text(payload_text, encoding="utf-8")
            os.replace(tmp, cache_path)
            if record_dir:
                rec_path = Path(record_dir) / f"{key}.json"
                rec_path.parent.mkdir(parents=True, exist_ok=True)
                rec_tmp = rec_path.with_suffix(".tmp")
                rec_tmp.write_text(payload_text, encoding="utf-8")
                os.replace(rec_tmp, rec_path)
            return parsed
        except (urllib.error.HTTPError, urllib.error.URLError, OSError, KeyError, json.JSONDecodeError) as exc:
            last_err = exc
            if isinstance(exc, urllib.error.HTTPError):
                detail = exc.read().decode("utf-8", "replace")
                if exc.code not in (429, 500, 502, 503, 504) or "PerDay" in detail or "GenerateRequestsPerDay" in detail:
                    raise RuntimeError(f"Gemini API error {exc.code}: {detail[:500]}") from exc
            if attempt < LLM_MAX_RETRIES:
                is_429 = isinstance(exc, urllib.error.HTTPError) and exc.code == 429
                wait = 15 * (attempt + 1) if is_429 else 2 ** (attempt + 1)
                time.sleep(wait)
    raise RuntimeError(f"Gemini API failed after retries: {last_err}")
