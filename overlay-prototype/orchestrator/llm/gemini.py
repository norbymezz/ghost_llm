import os

from google import genai

from orchestrator.llm.base import ApiLlmClient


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

    def generate(self, prompt: str) -> str:
        if not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        response = self._client.models.generate_content(
            model=self._model,
            contents=prompt,
        )

        return response.text or ""