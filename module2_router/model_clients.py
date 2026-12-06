"""Unified Vision-Language Model (VLM) router supporting multiple API providers."""

from __future__ import annotations

import base64
import mimetypes
import os
import time
from pathlib import Path
from typing import Any, Optional

import httpx  # Import upfront to avoid openai lazy-import race conditions in threads
from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from groq import Groq
from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI
from PIL import Image
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_TIMEOUT_SECONDS = 90.0
DEFAULT_MAX_TOKENS = 8192

# Verified free-tier vision models per provider (checked live against chart inputs).
RECOMMENDED_FREE_MODELS: dict[str, list[str]] = {
    "google": [
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-4-hydrogen",
        "gemma-4-26b-a4b-it",
    ],
    "nvidia": [
        "nvidia/nemotron-3.5-super-vl-120b-a12b",
        "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
        "minimaxai/minimax-m3.1-flash",
        "stepfun-ai/step-5-preview",
        "thinkingmachines/inkling-2-small",
    ],
    "cloudflare": [
        "@cf/meta/llama-4-scout-17b-16e-instruct",
        "@cf/mistralai/mistral-small-3.1-24b-instruct",
        "@cf/qwen/qwen3.8-27b",
        "@cf/google/gemma-4-26b-a4b-it",
    ],
    "openrouter": [
        "nvidia/nemotron-3.5-super-vl:free",
        "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
        "google/gemma-4-31b-it:free",
        "google/gemma-4-26b-a4b-it:free",
    ],
    "groq": [
        "meta-llama/llama-4-scout-17b-16e-instruct",
        "meta-llama/llama-4-maverick-17b-128e-instruct",
    ],
    "zai": [
        "glm-4.6v-flash",
    ],
}

NVIDIA_EXACT_MODELS = {
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
    "nvidia/cosmos-reason2-8b",
    "google/gemma-3-12b-it",
    "google/gemma-3-4b-it",
    "minimaxai/minimax-m3.1-flash",
    "stepfun-ai/step-5-preview",
    "thinkingmachines/inkling-2-small",
    "moonshotai/kimi-k3.1-pro",
    "mistralai/mistral-large-4-1t-a52b",
    "z-ai/glm-5.3-flash",
}

GROQ_EXACT_MODELS = {
    "llama-3.2-11b-vision-preview",
    "llama-3.2-90b-vision-preview",
    "meta-llama/llama-4-scout-17b-16e-instruct",
    "meta-llama/llama-4-maverick-17b-128e-instruct",
}


class NonRetryableProviderError(Exception):
    """Raised for permanent configuration, validation, or 4xx client errors."""


def _is_transient_error(exc: BaseException) -> bool:
    """Return True only for rate limits (429) and transient 5xx/network failures."""
    if isinstance(exc, NonRetryableProviderError):
        return False

    if isinstance(exc, (APITimeoutError, APIConnectionError, httpx.TimeoutException, httpx.ConnectError)):
        return True

    if isinstance(exc, APIStatusError):
        status = getattr(exc, "status_code", None)
        msg = str(exc).lower()
        # Permanent billing/quota=0 rejections should fail immediately rather than sleep-retry.
        if "insufficient balance" in msg or "no resource package" in msg or "limit: 0" in msg:
            return False
        return status in {408, 409, 429, 500, 502, 503, 504}

    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        msg = str(exc).lower()
        if code == 429 and ("limit: 0" in msg or "quota" in msg and "free_tier" in msg and "retry" not in msg):
            return False
        return code in {408, 429, 500, 502, 503, 504}

    # Fallback check for SDK-specific rate limit exceptions (e.g., groq.RateLimitError)
    status = getattr(exc, "status_code", None)
    if status in {408, 429, 500, 502, 503, 504}:
        return True

    return False


def _resolve_image_path(image_path: str) -> Path:
    """Resolve an image path relative to CWD or PROJECT_ROOT and verify it exists."""
    candidate = Path(image_path)
    if candidate.is_file():
        return candidate
    rooted = PROJECT_ROOT / image_path
    if rooted.is_file():
        return rooted
    raise NonRetryableProviderError(f"Image file not found: {image_path}")


def _encode_image_data_uri(image_path: Path) -> str:
    """Read an image file and encode it as a Base64 data URI."""
    mime_type, _ = mimetypes.guess_type(str(image_path))
    if not mime_type or not mime_type.startswith("image/"):
        mime_type = "image/png"
    encoded = base64.b64encode(image_path.read_bytes()).decode("utf-8")
    return f"data:{mime_type};base64,{encoded}"


def _message_text(value: Any) -> str:
    """Extract text from string or content-part fields returned by compatible APIs."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        parts = []
        for part in value:
            text = part.get("text") if isinstance(part, dict) else getattr(part, "text", None)
            if isinstance(text, str) and text.strip():
                parts.append(text.strip())
        return "\n".join(parts)
    return ""


class VLMRouter:
    """Unified router dispatching visual reasoning prompts across VLM providers."""

    def __init__(
        self,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_tokens = max_tokens
        self._clients: dict[str, Any] = {}

    @staticmethod
    def parse_model_target(model_name: str) -> tuple[str, str]:
        """Resolve `(provider, canonical_model_id)` from a model identifier.

        Supports optional explicit `provider:model_id` prefixes (e.g.
        `nvidia:google/gemma-3-12b-it` or `openrouter:nvidia/nemotron-3.5-super-vl:free`)
        as well as automatic detection from standard model IDs.
        """
        raw = model_name.strip()
        if ":" in raw:
            prefix, rest = raw.split(":", 1)
            prefix_lower = prefix.lower()
            if prefix_lower in {"google", "gemini", "groq", "openrouter", "nvidia", "cloudflare", "zai"}:
                provider = "google" if prefix_lower == "gemini" else prefix_lower
                return provider, rest.strip()

        lower = raw.lower()
        if lower.startswith("@cf/") or lower.startswith("@hf/"):
            return "cloudflare", raw
        if lower.endswith(":free") or lower.startswith("openrouter/"):
            return "openrouter", raw
        if lower.startswith("models/gemini-") or lower.startswith("models/gemma-"):
            return "google", raw.removeprefix("models/")
        if lower.startswith("gemini-") or (lower.startswith("gemma-") and "/" not in lower):
            return "google", raw
        if lower.startswith("glm-") and "/" not in lower:
            return "zai", raw
        if raw in GROQ_EXACT_MODELS or "vision-preview" in lower:
            return "groq", raw
        if raw in NVIDIA_EXACT_MODELS or (lower.startswith("nvidia/") and not lower.endswith(":free")):
            return "nvidia", raw
        if "/" in raw:
            return "openrouter", raw

        # Default fallback for any other model name routes through OpenRouter
        return "openrouter", raw

    def _require_env(self, var_name: str, provider: str) -> str:
        """Fetch an API key from environment or fail fast with a clear error."""
        val = os.getenv(var_name, "").strip()
        if not val or val.startswith("your_"):
            raise NonRetryableProviderError(
                f"{var_name} is not configured in .env for provider '{provider}'."
            )
        return val

    def _get_google_client(self) -> genai.Client:
        if "google" not in self._clients:
            api_key = self._require_env("GEMINI_API_KEY", "google")
            self._clients["google"] = genai.Client(
                api_key=api_key,
                http_options=genai_types.HttpOptions(
                    api_version="v1beta",
                    timeout=int(self.timeout_seconds * 1000),
                ),
            )
        return self._clients["google"]

    def _get_groq_client(self) -> Groq:
        if "groq" not in self._clients:
            api_key = self._require_env("GROQ_API_KEY", "groq")
            self._clients["groq"] = Groq(
                api_key=api_key,
                timeout=self.timeout_seconds,
                max_retries=0,
            )
        return self._clients["groq"]

    def _get_openai_compat_client(self, provider: str) -> OpenAI:
        if provider in self._clients:
            return self._clients[provider]

        if provider == "openrouter":
            api_key = self._require_env("OPENROUTER_API_KEY", provider)
            base_url = "https://openrouter.ai/api/v1"
            headers = {
                "HTTP-Referer": "https://github.com/visual-task-factory",
                "X-Title": "Visual Task Factory",
            }
        elif provider == "nvidia":
            api_key = self._require_env("NVIDIA_API_KEY", provider)
            base_url = "https://integrate.api.nvidia.com/v1"
            headers = {}
        elif provider == "cloudflare":
            api_key = self._require_env("CLOUDFLARE_API_TOKEN", provider)
            account_id = self._require_env("CLOUDFLARE_ACCOUNT_ID", provider)
            base_url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1"
            headers = {}
        elif provider == "zai":
            api_key = self._require_env("ZAI_API_KEY", provider)
            base_url = "https://api.z.ai/api/paas/v4"
            headers = {}
        else:
            raise NonRetryableProviderError(f"Unsupported OpenAI-compatible provider: {provider}")

        self._clients[provider] = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=self.timeout_seconds,
            max_retries=0,
            default_headers=headers,
        )
        return self._clients[provider]

    def _call_google(self, model_id: str, image_path: Path, prompt: str) -> tuple[str, int]:
        client = self._get_google_client()
        with Image.open(image_path) as img:
            loaded_img = img.copy()

        t0 = time.perf_counter()
        response = client.models.generate_content(
            model=model_id,
            contents=[loaded_img, prompt],
            config=genai_types.GenerateContentConfig(temperature=0.0),
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)

        text = getattr(response, "text", None)
        if text is None and getattr(response, "candidates", None):
            parts = response.candidates[0].content.parts or []
            text = "".join(getattr(part, "text", "") or "" for part in parts)
        return (text or "").strip(), latency_ms

    def _call_groq(self, model_id: str, image_path: Path, prompt: str) -> tuple[str, int]:
        client = self._get_groq_client()
        data_uri = _encode_image_data_uri(image_path)

        t0 = time.perf_counter()
        response = client.chat.completions.create(
            model=model_id,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": data_uri}},
                    ],
                }
            ],
            max_tokens=self.max_tokens,
            temperature=0.0,
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)
        msg = response.choices[0].message if response.choices else None
        text = _message_text(getattr(msg, "content", None)) if msg else ""
        return text, latency_ms

    def _call_openai_compat(
        self, provider: str, model_id: str, image_path: Path, prompt: str
    ) -> tuple[str, int]:
        client = self._get_openai_compat_client(provider)
        data_uri = _encode_image_data_uri(image_path)

        t0 = time.perf_counter()
        response = client.chat.completions.create(
            model=model_id,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": data_uri}},
                    ],
                }
            ],
            max_tokens=self.max_tokens,
            temperature=0.0,
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)
        msg = response.choices[0].message if response.choices else None
        text = _message_text(getattr(msg, "content", None)) if msg else ""
        if not text and msg:
            # Keep reasoning-only responses visible for diagnosis instead of storing a blank string.
            text = _message_text(getattr(msg, "reasoning_content", None))
        return text, latency_ms

    @retry(
        retry=retry_if_exception(_is_transient_error),
        stop=stop_after_attempt(4),  # 1 initial call + max 3 retries
        wait=wait_exponential(multiplier=1.5, min=2.0, max=20.0),
        reraise=True,
    )
    def _dispatch_with_retry(
        self, provider: str, model_id: str, image_path: Path, prompt: str
    ) -> tuple[str, int]:
        if provider == "google":
            return self._call_google(model_id, image_path, prompt)
        if provider == "groq":
            return self._call_groq(model_id, image_path, prompt)
        return self._call_openai_compat(provider, model_id, image_path, prompt)

    def predict(self, model_name: str, image_path: str, prompt: str) -> dict[str, Any]:
        """Run multimodal inference for a single image + prompt across any supported provider.

        Returns:
            Dictionary matching the Person 2 contract:
            {"provider": str, "raw_response": str, "latency_ms": int, "error": Optional[str]}
        """
        provider, model_id = self.parse_model_target(model_name)
        t_overall = time.perf_counter()
        try:
            resolved_image = _resolve_image_path(image_path)
            raw_response, latency_ms = self._dispatch_with_retry(
                provider=provider,
                model_id=model_id,
                image_path=resolved_image,
                prompt=prompt,
            )
            return {
                "provider": provider,
                "raw_response": raw_response,
                "latency_ms": latency_ms,
                "error": None,
            }
        except Exception as exc:
            latency_ms = int((time.perf_counter() - t_overall) * 1000)
            return {
                "provider": provider,
                "raw_response": "",
                "latency_ms": latency_ms,
                "error": f"{type(exc).__name__}: {exc}",
            }

    @staticmethod
    def configured_providers() -> dict[str, bool]:
        """Report which provider credentials are currently configured in the environment."""
        def _has(name: str) -> bool:
            val = os.getenv(name, "").strip()
            return bool(val) and not val.startswith("your_")

        return {
            "google": _has("GEMINI_API_KEY"),
            "nvidia": _has("NVIDIA_API_KEY"),
            "cloudflare": _has("CLOUDFLARE_API_TOKEN") and _has("CLOUDFLARE_ACCOUNT_ID"),
            "openrouter": _has("OPENROUTER_API_KEY"),
            "groq": _has("GROQ_API_KEY"),
            "zai": _has("ZAI_API_KEY"),
        }
