import os
import re
import httpx
import json
import logging
import asyncio
import hashlib
import sys
import time
from collections import OrderedDict

from typing import Dict, Union, Any
from app.config import settings

# Configure logging to stdout
logging.basicConfig(stream=sys.stdout, level=logging.INFO)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Global Throttle: max 1 Groq request per second across all users
# ---------------------------------------------------------------------------
class _GeminiThrottle:
    """Async-safe global throttle that ensures at most 1 req/sec to Groq."""

    def __init__(self, min_interval: float = 1.0):
        self._min_interval = min_interval
        self._lock = asyncio.Lock()
        self._last_request_time: float = 0.0

    async def wait(self):
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_request_time
            if elapsed < self._min_interval:
                wait_time = self._min_interval - elapsed
                logger.info(f"Throttle: waiting {wait_time:.2f}s before next Groq request")
                await asyncio.sleep(wait_time)
            self._last_request_time = time.monotonic()


_throttle = _GeminiThrottle(min_interval=1.0)


# ---------------------------------------------------------------------------
# Response Cache: TTL-based cache for identical AI inputs
# ---------------------------------------------------------------------------
class _ResponseCache:
    """In-memory TTL cache for Groq responses (max entries + time-based expiry)."""

    def __init__(self, ttl_seconds: float = 300.0, max_entries: int = 100):
        self._ttl = ttl_seconds
        self._max = max_entries
        self._store: OrderedDict[str, tuple[Any, float]] = OrderedDict()
        self._lock = asyncio.Lock()

    async def get(self, key: str) -> Any | None:
        async with self._lock:
            if key in self._store:
                value, ts = self._store[key]
                if time.monotonic() - ts < self._ttl:
                    # Move to end (most-recently used)
                    self._store.move_to_end(key)
                    logger.info("Cache hit for Groq request")
                    return value
                else:
                    # Expired
                    del self._store[key]
            return None

    async def put(self, key: str, value: Any) -> None:
        async with self._lock:
            if key in self._store:
                del self._store[key]
            self._store[key] = (value, time.monotonic())
            # Evict oldest entries if over capacity
            while len(self._store) > self._max:
                self._store.popitem(last=False)


_cache = _ResponseCache(ttl_seconds=300.0, max_entries=100)


# ---------------------------------------------------------------------------
# Duplicate Request Prevention
# ---------------------------------------------------------------------------
_inflight_locks: Dict[str, asyncio.Lock] = {}
_inflight_results: Dict[str, Any] = {}


def _request_hash(prompt_data: str) -> str:
    """Create a short hash of the request payload to detect duplicates."""
    return hashlib.md5(prompt_data.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Retry helpers
# ---------------------------------------------------------------------------
_MAX_RETRIES = 3
_BACKOFF_BASE = 2  # seconds: 2s, 4s, 8s (total ~14s max wait)


async def _do_post(client: httpx.AsyncClient, url: str, headers: dict, payload: dict) -> httpx.Response:
    """
    POST to Groq with retry logic for both timeouts AND 429 rate-limit errors.
    Uses exponential backoff: 2s → 4s → 8s.
    Also respects the Retry-After header if present (capped at 10s).
    """
    for attempt in range(_MAX_RETRIES):
        try:
            response = await client.post(url, headers=headers, json=payload)

            if response.status_code == 429:
                if attempt < _MAX_RETRIES - 1:
                    # Respect Retry-After header if present, but cap at 10s
                    retry_after = response.headers.get("Retry-After")
                    if retry_after:
                        try:
                            wait = min(int(retry_after), 10)
                        except ValueError:
                            wait = _BACKOFF_BASE * (2 ** attempt)
                    else:
                        wait = _BACKOFF_BASE * (2 ** attempt)  # 2s, 4s, 8s
                    logger.warning(
                        f"Groq 429 rate-limited, retrying in {wait}s "
                        f"(attempt {attempt + 1}/{_MAX_RETRIES})"
                    )
                    await asyncio.sleep(wait)
                    continue
                else:
                    logger.error("Groq API Quota Exceeded after all retries")
                    raise Exception("Groq API Quota Exceeded — please wait a few minutes and try again")

            if response.status_code != 200:
                error_body = response.text
                logger.error(f"Groq API error: {response.status_code} - {error_body}")
                raise Exception(f"Groq API error {response.status_code}: {error_body}")

            return response

        except httpx.TimeoutException:
            if attempt < _MAX_RETRIES - 1:
                wait = _BACKOFF_BASE * (2 ** attempt)
                logger.warning(
                    f"Groq API timeout, retrying in {wait}s "
                    f"(attempt {attempt + 1}/{_MAX_RETRIES})"
                )
                await asyncio.sleep(wait)
            else:
                logger.error("Groq API timeout after all retries")
                raise Exception("Groq API timeout")

    # Should never reach here, but just in case
    raise Exception("Groq API request failed after all retries")


# ---------------------------------------------------------------------------
# Public API: gemini_generate
# ---------------------------------------------------------------------------

def extract_json_from_text(text: str):
    """
    Robustly extract the first valid JSON object from text using a stack-based approach.
    Handles markdown code blocks and surrounding text.
    """
    # 1. Attempt direct parse
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 2. Markdown cleanup (remove ```json ... ```)
    # This regex removes the code block syntax but keeps the content inside.
    # It handles ```json, ```JSON, or just ```
    text = re.sub(r'```(?:json|JSON)?\s*(.*?)\s*```', r'\1', text, flags=re.DOTALL)

    # 3. Stack-based extraction for the first JSON object '{...}'
    # We look for the first '{' and track balance until we find the matching '}'.
    try:
        start_idx = text.find('{')
        if start_idx == -1:
             raise ValueError("No JSON object found (no '{')")

        balance = 0
        for i in range(start_idx, len(text)):
            char = text[i]
            if char == '{':
                balance += 1
            elif char == '}':
                balance -= 1
                if balance == 0:
                    # Found the matching closing brace
                    json_str = text[start_idx : i+1]
                    return json.loads(json_str)
        
        # If we loop through without balance returning to 0
        raise ValueError("Unbalanced JSON braces")

    except (json.JSONDecodeError, ValueError):
        # 4. Last resort: simple regex (greedy) - mostly for when the stack fails due to weirdness
        # but usually stack is better. We'll try the old regex just in case stack missed something subtle?
        # Actually proper stack is safer. If stack failed to parse, regex might find "valid-looking" invalid json.
        # Let's stick to the stack result failure.
        raise ValueError("Failed to extract valid JSON object from text")


# ---------------------------------------------------------------------------
# Public API: gemini_generate
# ---------------------------------------------------------------------------
async def gemini_generate(system_prompt: str, user_prompt: str, json_mode: bool = True) -> Union[Dict[str, Any], str]:
    """
    Generates content using Groq API (OpenAI-compatible).

    Args:
        system_prompt: The system instruction for the model.
        user_prompt: The user's input prompt.
        json_mode: Whether to request JSON output.

    Returns:
        A dictionary if json_mode is True and parsing succeeds, otherwise the raw string response.
    """
    if not settings.GROQ_API_KEY:
        logger.error("GROQ_API_KEY is not set")
        raise Exception("Groq API key not configured")

    url = f"{settings.GROQ_BASE}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.GROQ_API_KEY}",
        "Content-Type": "application/json"
    }

    # Prepare logic for JSON Mode
    final_system_prompt = system_prompt
    temperature = 0.0  # Default to 0 globally, but definitely for JSON
    
    payload: dict[str, Any] = {
        "model": settings.GROQ_MODEL,
        "max_tokens": 1024,
    }

    if json_mode:
        # Enforce strict system prompt for JSON to guide the model
        strict_instruction = " Return ONLY valid JSON. No explanation. No markdown. No extra text."
        if final_system_prompt:
             if strict_instruction.strip() not in final_system_prompt:
                final_system_prompt += strict_instruction
        else:
             final_system_prompt = strict_instruction.strip()
        
        # Force strict deterministic output
        temperature = 0.0
        
        # Enable Groq's native JSON mode
        payload["response_format"] = {"type": "json_object"}

    # Construct OpenAI-compatible messages
    messages = []
    if final_system_prompt:
        messages.append({"role": "system", "content": final_system_prompt})
    messages.append({"role": "user", "content": user_prompt})

    payload.update({
        "messages": messages,
        "temperature": temperature,
    })

    # --- Cache lookup ---
    full_prompt = f"{final_system_prompt}\n\nUser: {user_prompt}" if final_system_prompt else user_prompt
    req_key = _request_hash(full_prompt)
    cached = await _cache.get(req_key)
    if cached is not None:
        return cached

    # --- Duplicate request prevention ---
    if req_key not in _inflight_locks:
        _inflight_locks[req_key] = asyncio.Lock()

    async with _inflight_locks[req_key]:
        # If a result was cached by a previous identical in-flight request, return it
        if req_key in _inflight_results:
            result = _inflight_results.pop(req_key)
            logger.info("Returning de-duplicated Groq result")
            return result

        # --- Global throttle ---
        await _throttle.wait()

        try:
            async with httpx.AsyncClient(timeout=settings.PROVIDER_TIMEOUT_SECS) as client:
                response = await _do_post(client, url, headers, payload)

            data = response.json()

            # Extract text from Groq (OpenAI-compatible) response
            try:
                generated_text = data["choices"][0]["message"]["content"]
            except (KeyError, IndexError) as e:
                logger.error(f"Failed to parse Groq response structure: {e}")
                raise Exception("Invalid response format from Groq")

            if json_mode:
                try:
                    result = extract_json_from_text(generated_text)
                    _inflight_results[req_key] = result
                    await _cache.put(req_key, result)
                    return result
                except (json.JSONDecodeError, ValueError) as e:
                    logger.warning(f"Failed to parse JSON from Groq response: {e}. Returning raw text.")
                    # Return raw text so caller can decide what to do (e.g. log it), 
                    # though ideally they wanted a dict.
                    return generated_text

            return generated_text

        except Exception as e:
            logger.error(f"Groq API unexpected error: {e}")
            raise

    raise Exception("Failed to generate content from Groq")


# ---------------------------------------------------------------------------
# Public API: gemini_chat
# ---------------------------------------------------------------------------
async def gemini_chat(system_prompt: str, messages: list[dict]) -> str:
    """
    Sends a chat message to the Groq API (OpenAI-compatible).

    Args:
        system_prompt: The system instruction for the model.
        messages: List of message dicts with 'role' and 'content'.

    Returns:
        The generated response text.
    """
    if not settings.GROQ_API_KEY:
        logger.error("GROQ_API_KEY is not set")
        raise Exception("Groq API key not configured")

    url = f"{settings.GROQ_BASE}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.GROQ_API_KEY}",
        "Content-Type": "application/json"
    }

    # Build OpenAI-compatible messages list with system prompt
    groq_messages = [{"role": "system", "content": system_prompt}]
    for msg in messages:
        groq_messages.append({
            "role": msg["role"],
            "content": msg["content"]
        })

    payload = {
        "model": settings.GROQ_MODEL,
        "messages": groq_messages,
        "temperature": 0.7,
        "max_tokens": 1024,
    }

    # --- Cache lookup (hash the last user message) ---
    last_user_msg = messages[-1]["content"] if messages else ""
    req_key = _request_hash(f"chat:{last_user_msg}")
    cached = await _cache.get(req_key)
    if cached is not None:
        return cached

    # --- Duplicate request prevention ---
    if req_key not in _inflight_locks:
        _inflight_locks[req_key] = asyncio.Lock()

    async with _inflight_locks[req_key]:
        if req_key in _inflight_results:
            result = _inflight_results.pop(req_key)
            logger.info("Returning de-duplicated Groq chat result")
            return result

        # --- Global throttle ---
        await _throttle.wait()

        try:
            async with httpx.AsyncClient(timeout=settings.PROVIDER_TIMEOUT_SECS) as client:
                response = await _do_post(client, url, headers, payload)

            data = response.json()

            try:
                generated_text = data["choices"][0]["message"]["content"]
                _inflight_results[req_key] = generated_text
                await _cache.put(req_key, generated_text)
                return generated_text
            except (KeyError, IndexError) as e:
                logger.error(f"Failed to parse Groq response structure: {e}")
                raise Exception("Invalid response format from Groq")

        except Exception as e:
            logger.error(f"Groq API unexpected error: {e}")
            raise

    raise Exception("Failed to generate chat response from Groq")
