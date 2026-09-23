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

    def generate(self, prompt: str, system_prompt: str = "") -> str:
        """Send a prompt to the LLM and return the text response."""
        if self.provider == "gemini":
            return self._call_gemini(prompt, system_prompt)
        elif self.provider == "openai":
            return self._call_openai(prompt, system_prompt)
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
                        "evidence_ids": ["S1", "P1"]
                    },
                    {
                        "text": "The University of Zurich is located in Zurich.",
                        "evidence_ids": ["S2", "P2"]
                    }
                ]
            }

        raw = self.generate(prompt, system_prompt)
        return self._parse_json(raw)

    # ── Provider implementations ─────────────────────────────

    def _call_gemini(self, prompt: str, system_prompt: str) -> str:
        try:
            import google.generativeai as genai  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ImportError(
                "google-generativeai is required for Gemini. "
                "Install with: pip install google-generativeai"
            ) from exc

        genai.configure(api_key=self.api_key)
        model = genai.GenerativeModel(
            model_name=self.model,
            system_instruction=system_prompt or None,
            generation_config=genai.types.GenerationConfig(
                temperature=self.temperature,
                max_output_tokens=self.max_tokens,
            ),
        )
        response = model.generate_content(prompt)
        text = response.text
        logger.debug("Gemini response length: %d chars", len(text))
        return text

    def _call_openai(self, prompt: str, system_prompt: str) -> str:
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

        response = client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
        )
        text = response.choices[0].message.content or ""
        logger.debug("OpenAI response length: %d chars", len(text))
        return text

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
