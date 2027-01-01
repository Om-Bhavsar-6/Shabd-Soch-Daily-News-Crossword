"""Single-provider Gemini LLM wrapper with structured JSON parsing and retry."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import TypeVar

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError

load_dotenv()

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """Raised when the LLM backend is unavailable or returns invalid structured output."""


@dataclass
class TokenUsage:
    calls: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0

    def add(self, prompt: int, output: int) -> None:
        self.calls += 1
        self.prompt_tokens += prompt
        self.output_tokens += output


@dataclass
class GeminiClient:
    """Thin wrapper around google-genai supporting strict Pydantic JSON outputs."""

    model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))
    api_key: str | None = field(default_factory=lambda: os.getenv("GEMINI_API_KEY") or None)
    usage: TokenUsage = field(default_factory=TokenUsage)
    _client: genai.Client | None = field(default=None, init=False, repr=False)

    def _get_client(self) -> genai.Client:
        if self._client is not None:
            return self._client
        key = self.api_key or os.getenv("GEMINI_API_KEY")
        if not key:
            raise LLMError(
                "GEMINI_API_KEY is not set. Add it to .env or environment variables before running LLM commands."
            )
        self._client = genai.Client(api_key=key)
        return self._client

    @staticmethod
    def _extract_json_text(raw: str) -> str:
        text = raw.strip()
        if text.startswith("```"):
            match = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL)
            if match:
                return match.group(1).strip()
        return text

    def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        temperature: float = 0.2,
        max_output_tokens: int = 2048,
        retries: int = 5,
    ) -> T:
        """Call Gemini requesting JSON matching `schema`, retrying transient/parse errors."""
        client = self._get_client()
        last_err: Exception | None = None
        prompt_to_send = user_prompt

        for attempt in range(retries + 1):
            try:
                config_kwargs: dict = {
                    "system_instruction": system_prompt,
                    "temperature": temperature,
                    "max_output_tokens": max_output_tokens,
                    "response_mime_type": "application/json",
                    "response_schema": schema,
                }
                # Disable internal thinking budget on Gemini 2.5 models so structured JSON
                # does not truncate mid-string by burning max_output_tokens on reasoning tokens.
                if "2.5" in self.model and hasattr(types, "ThinkingConfig"):
                    config_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)

                response = client.models.generate_content(
                    model=self.model,
                    contents=prompt_to_send,
                    config=types.GenerateContentConfig(**config_kwargs),
                )
                meta = getattr(response, "usage_metadata", None)
                if meta is not None:
                    self.usage.add(
                        int(getattr(meta, "prompt_token_count", 0) or 0),
                        int(getattr(meta, "candidates_token_count", 0) or 0),
                    )
                else:
                    self.usage.add(0, 0)

                candidates_resp = getattr(response, "candidates", None) or []
                if candidates_resp:
                    finish_reason = str(getattr(candidates_resp[0], "finish_reason", "") or "")
                    if "MAX_TOKENS" in finish_reason.upper():
                        raise json.JSONDecodeError(
                            f"Output truncated (finish_reason={finish_reason}; increase max_output_tokens={max_output_tokens})",
                            "",
                            0,
                        )

                raw_text = response.text or ""
                cleaned = self._extract_json_text(raw_text)
                payload = json.loads(cleaned, strict=False)
                return schema.model_validate(payload)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_err = exc
                prompt_to_send = (
                    f"{user_prompt}\n\n"
                    f"PREVIOUS OUTPUT FAILED VALIDATION ({type(exc).__name__}: {exc}). "
                    "Return ONLY valid JSON matching the requested schema."
                )
            except Exception as exc:
                last_err = exc
                if attempt < retries:
                    delay = 1.5 * (attempt + 1)
                    err_str = str(exc)
                    if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                        m = re.search(r"retry in (\d+(?:\.\d+)?)s", err_str, flags=re.IGNORECASE)
                        if not m:
                            m = re.search(r"retryDelay['\"]?\s*:\s*['\"]?(\d+(?:\.\d+)?)s", err_str)
                        delay = (float(m.group(1)) + 2.0) if m else 30.0
                    time.sleep(delay)

        raise LLMError(f"Gemini generate_json failed after {retries + 1} attempts: {last_err}")
