import os
from collections.abc import Iterator
from google import genai

from orchestrator.llm.base import ApiLlmClient
from google.genai import types

class GeminiClient(ApiLlmClient):
    """Gemini implementation of the LLM client interface."""

    def __init__(self, model: str = "gemini-3.5-flash-lite", api_key: str | None = None):
        if not model:
            raise ValueError("A Gemini model name is required.")

        api_key = api_key or os.getenv("GEMINI_API_KEY")

        if not api_key:
            raise RuntimeError("GEMINI_API_KEY environment variable is not set.")

        self._client = genai.Client(api_key=api_key)
        self._model = model

    def generate(self, prompt: str, system_context: str | None = None) -> str:
        if not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        response = self._client.models.generate_content(
            model=self._model,
            contents=prompt,
            config=(
                types.GenerateContentConfig(system_instruction=system_context)
                if system_context
                else None
            ),
        )

        return response.text or ""

    def generate_stream(
        self,
        prompt: str,
        system_context: str | None = None,
    ) -> Iterator[str]:
        if not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        stream = self._client.models.generate_content_stream(
            model=self._model,
            contents=prompt,
            config=(
                types.GenerateContentConfig(system_instruction=system_context)
                if system_context
                else None
            ),
        )

        for chunk in stream:
            text = chunk.text
            if text:
                yield text
