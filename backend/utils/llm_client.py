"""
Dynamic GraphRAG — Lightweight LLM Client

Provider-agnostic wrapper for calling LLM APIs (Gemini / OpenAI).
Used by the extraction pipeline in Phase 1 and the generation
service in Phase 4.
"""

from __future__ import annotations

import json
import re
from typing import Any

from backend.utils.logging import get_logger

logger = get_logger(__name__)


class LLMClient:
    """Thin wrapper around Gemini and OpenAI APIs.

    Parameters
    ----------
    provider : str
        ``"gemini"`` or ``"openai"``.
    model : str
        Model name (e.g. ``"gemini-2.0-flash"`` or ``"gpt-4o-mini"``).
    api_key : str
        API key for the chosen provider.
    temperature : float
        Sampling temperature.
    max_tokens : int
        Maximum tokens in the response.
    """

    def __init__(
        self,
        provider: str = "gemini",
        model: str = "gemini-2.0-flash",
        api_key: str = "",
        temperature: float = 0.1,
        max_tokens: int = 4096,
    ) -> None:
        self.provider = provider.lower()
        self.model = model
        self.api_key = api_key
        self.temperature = temperature
        self.max_tokens = max_tokens

        if not self.api_key:
            raise ValueError(
                f"API key is required for LLM provider '{self.provider}'. "
                "Set LLM_API_KEY in your .env file."
            )

    # ── Public API ───────────────────────────────────────────

    def generate(self, prompt: str, system_prompt: str = "", json_mode: bool = False) -> str:
        """Send a prompt to the LLM and return the text response."""
        if self.provider == "gemini":
            return self._call_gemini(prompt, system_prompt, json_mode)
        elif self.provider == "openai":
            return self._call_openai(prompt, system_prompt, json_mode)
        elif self.provider == "groq":
            return self._call_groq(prompt, system_prompt, json_mode)
        else:
            raise ValueError(f"Unsupported LLM provider: {self.provider}")

    def generate_json(self, prompt: str, system_prompt: str = "") -> dict:
        """Call the LLM to generate a JSON response and parse it.
        
        If the provider is Gemini and the API key is the local dev placeholder,
        return a static mock response so the frontend UI can be manually verified
        without requiring actual API credentials.
        """
        if self.provider == "gemini" and self.api_key == "test-api-key-for-local-dev":
            logger.info("Using mock LLM response (test-api-key-for-local-dev).")
            # Create a mock response mimicking the expected GeneratedAnswer format
            return {
                "answer": "Albert Einstein worked at the University of Zurich, which is located in Zurich.",
                "claims": [
                    {
                        "text": "Albert Einstein worked at the University of Zurich.",
                        "evidence_ids": []
                    },
                    {
                        "text": "The University of Zurich is located in Zurich.",
                        "evidence_ids": []
                    }
                ]
            }

        raw = self.generate(prompt, system_prompt, json_mode=True)
        return self._parse_json(raw)

    # ── Provider implementations ─────────────────────────────

    def _call_gemini(self, prompt: str, system_prompt: str, json_mode: bool = False) -> str:
        try:
            import google.generativeai as genai  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ImportError(
                "google-generativeai is required for Gemini. "
                "Install with: pip install google-generativeai"
            ) from exc

        genai.configure(api_key=self.api_key)
        
        generation_config_kwargs = {
            "temperature": self.temperature,
            "max_output_tokens": self.max_tokens,
        }
        if json_mode:
            generation_config_kwargs["response_mime_type"] = "application/json"

        model = genai.GenerativeModel(
            model_name=self.model,
            system_instruction=system_prompt or None,
            generation_config=genai.types.GenerationConfig(**generation_config_kwargs),
        )
        response = model.generate_content(prompt)
        text = response.text
        logger.debug("Gemini response length: %d chars", len(text))
        return text

    def _call_openai(self, prompt: str, system_prompt: str, json_mode: bool = False) -> str:
        try:
            from openai import OpenAI  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ImportError(
                "openai is required for OpenAI provider. "
                "Install with: pip install openai"
            ) from exc

        client = OpenAI(api_key=self.api_key)
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        kwargs = {}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        response = client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            **kwargs,
        )
        text = response.choices[0].message.content or ""
        logger.debug("OpenAI response length: %d chars", len(text))
        return text

    def _call_groq(self, prompt: str, system_prompt: str, json_mode: bool = False) -> str:
        import httpx
        
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }

        # NOTE: Groq's qwen/llama models do NOT support response_format=json_object.
        # Sending it causes WinError 10054 (connection forcibly closed by server).
        # JSON is extracted from the raw text via _parse_json() instead.

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        try:
            response = httpx.post(
                "https://api.groq.com/openai/v1/chat/completions",
                json=payload,
                headers=headers,
                timeout=60.0
            )

            # Handle 429 rate limit: wait and retry once
            if response.status_code == 429:
                import re as _re, time as _time
                wait = 15.0  # default wait
                try:
                    detail = response.json().get("error", {}).get("message", "")
                    m = _re.search(r"try again in ([\d.]+)s", detail)
                    if m:
                        wait = float(m.group(1)) + 1.0
                except Exception:
                    pass
                logger.warning("Groq rate limit hit — waiting %.1fs then retrying", wait)
                _time.sleep(wait)
                response = httpx.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    json=payload,
                    headers=headers,
                    timeout=60.0
                )

            response.raise_for_status()
            data = response.json()
            text = data["choices"][0]["message"]["content"] or ""
            logger.debug("Groq response length: %d chars", len(text))
            return text
        except httpx.HTTPError as exc:
            error_details = ""
            if hasattr(exc, "response") and exc.response is not None:
                error_details = exc.response.text
            
            # If model not found, try to fetch the available models for this API key
            available_models = ""
            try:
                models_resp = httpx.get("https://api.groq.com/openai/v1/models", headers=headers, timeout=10.0)
                if models_resp.status_code == 200:
                    models_data = models_resp.json()
                    model_ids = [m["id"] for m in models_data.get("data", [])]
                    available_models = f" | Available Models for your key: {', '.join(model_ids)}"
            except Exception:
                pass

            logger.error("Groq API request failed: %s - %s", exc, error_details)
            raise RuntimeError(f"Groq API request failed: {exc} | Details: {error_details}{available_models}")

    # ── Helpers ──────────────────────────────────────────────

    @staticmethod
    def _parse_json(raw: str) -> Any:
        """Extract and parse JSON from LLM output.

        Handles markdown code fences like ```json ... ```.
        """
        # Try direct parse first
        stripped = raw.strip()
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            pass

        # Strip markdown code fences
        pattern = r"```(?:json)?\s*\n?(.*?)\n?\s*```"
        match = re.search(pattern, stripped, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1).strip())
            except json.JSONDecodeError:
                pass

        raise ValueError(
            f"Could not parse JSON from LLM response. "
            f"Raw output (first 500 chars): {stripped[:500]}"
        )
