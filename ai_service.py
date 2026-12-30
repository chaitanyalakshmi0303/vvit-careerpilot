"""
Centralized AI Service & Health-Check Layer for VVIT CareerPilot.
Provides multi-model failover, API key verification, structured health checks,
and Google GenAI SDK integration with REST fallback.
"""

import os
import re
import time
import logging
from typing import Dict, List, Any, Tuple

import requests
from dotenv import load_dotenv

from auth_manager import get_env_or_secret

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), encoding="utf-8-sig")
load_dotenv(encoding="utf-8-sig")

logger = logging.getLogger("CareerPilot.AIService")

# Verified current Gemini model lineup with automatic deduplicated failover
DEFAULT_TEXT_MODEL = "gemini-3.6-flash"
_FALLBACK_CANDIDATES = [
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-4-hydrogen",
]

API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
REQUEST_TIMEOUT = 25
TOTAL_DEADLINE = 55
MAX_OUTPUT_TOKENS = 4096


def get_primary_model() -> str:
    return get_env_or_secret("GEMINI_TEXT_MODEL", DEFAULT_TEXT_MODEL) or DEFAULT_TEXT_MODEL


def get_model_fallback_chain() -> List[str]:
    primary = get_primary_model()
    ordered = [primary] + _FALLBACK_CANDIDATES
    seen = set()
    chain: List[str] = []
    for m in ordered:
        clean = (m or "").strip()
        if clean and clean not in seen:
            seen.add(clean)
            chain.append(clean)
    return chain


class AIServiceError(Exception):
    """Custom exception containing sanitized, user-safe error codes and messages."""
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def get_api_key() -> str:
    """Safely retrieves the Gemini API key from environment variables or Streamlit secrets."""
    return get_env_or_secret("GEMINI_API_KEY", "")


def scrub_sensitive_info(text: str, key: str = "") -> str:
    """Removes API keys from logs and output text."""
    txt = str(text or "")
    if key:
        txt = txt.replace(key, "******")
    return re.sub(r"(key=)[^&\s\"']+", r"\1******", txt)[:400]


def check_ai_health() -> Dict[str, Any]:
    """
    Checks Gemini API key validity and finds the first operational model in the fallback chain.
    Returns: {status: str, model: str, latency_ms: int, message: str}
    Statuses: READY, MISSING_API_KEY, INVALID_API_KEY, MODEL_NOT_FOUND, QUOTA_EXCEEDED, NETWORK_ERROR, UNKNOWN_ERROR
    """
    key = get_api_key()
    primary = get_primary_model()
    if not key:
        return {
            "status": "MISSING_API_KEY",
            "model": primary,
            "latency_ms": 0,
            "message": "GEMINI_API_KEY is not configured. Add it to .env or Streamlit Secrets to enable live AI interviews, resume critiques, and company briefs.",
        }

    headers = {"Content-Type": "application/json", "x-goog-api-key": key}
    payload = {
        "contents": [{"role": "user", "parts": [{"text": "ping"}]}],
        "generationConfig": {"maxOutputTokens": 4},
    }

    last_status = "UNKNOWN_ERROR"
    last_message = "Unable to verify Gemini API status."
    last_latency = 0

    for model_name in get_model_fallback_chain():
        url = f"{API_BASE}/{model_name}:generateContent"
        t0 = time.time()
        try:
            res = requests.post(url, json=payload, headers=headers, timeout=10)
            last_latency = int((time.time() - t0) * 1000)

            if res.status_code == 200:
                note = "" if model_name == primary else f" (fallback from {primary})"
                return {
                    "status": "READY",
                    "model": model_name,
                    "latency_ms": last_latency,
                    "message": f"Connected to {model_name}{note} ({last_latency} ms).",
                }

            try:
                body = res.json().get("error", {}) if res.content else {}
                err_msg = str(body.get("message", res.text))
            except ValueError:
                err_msg = res.text or ""
            low = err_msg.lower()

            if res.status_code in (401, 403) or "api key not valid" in low or "api_key_invalid" in low:
                return {
                    "status": "INVALID_API_KEY",
                    "model": model_name,
                    "latency_ms": last_latency,
                    "message": "Gemini API key was rejected (invalid or missing permissions). Verify GEMINI_API_KEY.",
                }
            if res.status_code == 404 or "not found" in low:
                last_status = "MODEL_NOT_FOUND"
                last_message = f"Configured model '{model_name}' was not found."
                continue
            if res.status_code == 429 or "quota" in low or "rate" in low:
                last_status = "QUOTA_EXCEEDED"
                last_message = "Gemini rate limit or quota exceeded. Please try again shortly."
                continue

            last_status = "UNKNOWN_ERROR"
            last_message = f"Gemini returned HTTP {res.status_code}: {scrub_sensitive_info(err_msg, key)}"
        except requests.exceptions.RequestException as exc:
            last_latency = int((time.time() - t0) * 1000)
            return {
                "status": "NETWORK_ERROR",
                "model": model_name,
                "latency_ms": last_latency,
                "message": f"Network error connecting to Gemini API: {type(exc).__name__}",
            }

    return {
        "status": last_status,
        "model": primary,
        "latency_ms": last_latency,
        "message": last_message,
    }


def format_gemini_turns(history_payload: list, user_message: str) -> List[Dict[str, Any]]:
    """Formats conversation history into strict alternating user/model turns."""
    turns: List[Dict[str, Any]] = []
    for h in history_payload or []:
        content = str(h.get("content") or "").strip()
        if not content:
            continue
        role = "user" if h.get("role") == "user" else "model"
        if turns and turns[-1]["role"] == role:
            turns[-1]["parts"][0]["text"] += "\n\n" + content
        else:
            turns.append({"role": role, "parts": [{"text": content}]})

    while turns and turns[0]["role"] != "user":
        turns.pop(0)

    clean_msg = str(user_message or "").strip()
    if clean_msg:
        if turns and turns[-1]["role"] == "user":
            if turns[-1]["parts"][0]["text"] != clean_msg:
                turns[-1]["parts"][0]["text"] += "\n\n" + clean_msg
        else:
            turns.append({"role": "user", "parts": [{"text": clean_msg}]})

    return turns


def generate_text_content(
    system_prompt: str,
    history_payload: list,
    user_message: str,
    temperature: float = 0.6,
    max_tokens: int = MAX_OUTPUT_TOKENS,
) -> Tuple[str, str]:
    """
    Executes content generation across the active model fallback chain.
    Returns: (generated_text, model_name_used)
    Raises: AIServiceError on configuration, quota, network, or API failure.
    """
    key = get_api_key()
    if not key:
        raise AIServiceError(
            "MISSING_API_KEY",
            "GEMINI_API_KEY is not configured. Add it to your .env file or Streamlit Cloud Secrets.",
        )

    formatted_contents = format_gemini_turns(history_payload, user_message)
    if not formatted_contents:
        raise AIServiceError("EMPTY_PROMPT", "Cannot send an empty message to the AI service.")

    models = get_model_fallback_chain()
    last_err_code = "UNKNOWN_ERROR"
    last_err_msg = "No response received from Gemini models."

    # 1. Primary path: Official Google GenAI SDK
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=key)
        sdk_contents = [
            types.Content(role=t["role"], parts=[types.Part.from_text(text=t["parts"][0]["text"])])
            for t in formatted_contents
        ]

        for model_name in models:
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=sdk_contents,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=temperature,
                        max_output_tokens=max_tokens,
                    ),
                )
                txt = (getattr(resp, "text", None) or "").strip()
                if txt:
                    return txt, model_name
                last_err_code = "EMPTY_RESPONSE"
                last_err_msg = f"Model {model_name} returned an empty response."
            except Exception as sdk_err:
                err_raw = scrub_sensitive_info(str(sdk_err), key)
                err_low = err_raw.lower()
                logger.warning("SDK failure on %s: %s", model_name, err_low[:160])

                if any(tok in err_low for tok in ("401", "403", "api_key_invalid", "api key not valid", "unauthenticated")):
                    raise AIServiceError("INVALID_API_KEY", "Gemini API key was rejected or lacks permission.")
                if "404" in err_low or "not found" in err_low:
                    last_err_code = "MODEL_NOT_FOUND"
                    last_err_msg = f"Model {model_name} is unavailable."
                    continue
                if "429" in err_low or "quota" in err_low or "resource_exhausted" in err_low:
                    last_err_code = "RATE_LIMITED"
                    last_err_msg = "Gemini API rate limit or quota exceeded."
                    continue
                last_err_code = "SDK_ERROR"
                last_err_msg = err_raw
    except ImportError:
        pass

    # 2. REST Fallback Pipeline (handles environments where google-genai isn't installed or SDK failed)
    body = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": formatted_contents,
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        },
    }
    headers = {"Content-Type": "application/json", "x-goog-api-key": key}
    deadline = time.time() + TOTAL_DEADLINE

    for model_name in models:
        remaining = deadline - time.time()
        if remaining <= 2:
            break

        url = f"{API_BASE}/{model_name}:generateContent"
        try:
            resp = requests.post(url, json=body, headers=headers, timeout=min(REQUEST_TIMEOUT, remaining))
            if resp.status_code == 200:
                data = resp.json()
                cands = data.get("candidates", [])
                if cands:
                    parts = (cands[0].get("content") or {}).get("parts", [])
                    txt = "".join(
                        p.get("text", "")
                        for p in parts
                        if isinstance(p, dict) and not p.get("thought")
                    ).strip()
                    if txt:
                        return txt, model_name
                last_err_code = "EMPTY_RESPONSE"
                last_err_msg = f"Model {model_name} returned no text candidates."
                continue

            if resp.status_code in (401, 403):
                raise AIServiceError("INVALID_API_KEY", "Gemini API key is invalid or expired.")
            if resp.status_code == 404:
                last_err_code = "MODEL_NOT_FOUND"
                last_err_msg = f"Model {model_name} not available on current endpoint."
                continue
            if resp.status_code == 429:
                last_err_code = "RATE_LIMITED"
                last_err_msg = "Gemini API quota exceeded. Retrying fallback model..."
                continue

            last_err_code = f"HTTP_{resp.status_code}"
            last_err_msg = scrub_sensitive_info(resp.text, key)
        except requests.exceptions.RequestException as net_err:
            last_err_code = "NETWORK_ERROR"
            last_err_msg = f"Network connection error: {type(net_err).__name__}"
            continue

    raise AIServiceError(last_err_code, f"Unable to generate AI response ({last_err_code}: {last_err_msg})")
