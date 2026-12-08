import os
import queue
import threading
from collections.abc import Iterator

from google import genai
from google.genai import types

from orchestrator.llm.base import ApiLlmClient


FIRST_CHUNK_TIMEOUT = 10


class GeminiClient(ApiLlmClient):
    """Gemini implementation of the LLM client interface."""

    def __init__(
        self,
        model: str = "gemini-3.5-flash-lite",
        api_key: str | None = None,
    ):
        if not model:
            raise ValueError("A Gemini model name is required.")

        api_key = api_key or os.getenv("GEMINI_API_KEY")

        if not api_key:
            raise RuntimeError(
                "GEMINI_API_KEY environment variable is not set."
            )

        self._client = genai.Client(api_key=api_key)
        self._model = model

    def generate(
        self,
        prompt: str,
        system_context: str | None = None,
    ) -> str:
        if not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        response = self._client.models.generate_content(
            model=self._model,
            contents=prompt,
            config=(
                types.GenerateContentConfig(
                    system_instruction=system_context
                )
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

        chunks: queue.Queue[tuple[str, object]] = queue.Queue()
        cancelled = threading.Event()

        def produce() -> None:
            try:
                stream = self._client.models.generate_content_stream(
                    model=self._model,
                    contents=prompt,
                    config=(
                        types.GenerateContentConfig(
                            system_instruction=system_context
                        )
                        if system_context
                        else None
                    ),
                )

                for chunk in stream:
                    if cancelled.is_set():
                        break

                    text = chunk.text
                    if text:
                        chunks.put(("text", text))

            except Exception as exc:
                if not cancelled.is_set():
                    chunks.put(("error", exc))

            finally:
                if not cancelled.is_set():
                    chunks.put(("done", None))

        producer = threading.Thread(
            target=produce,
            name="gemini-stream",
            daemon=True,
        )
        producer.start()

        try:
            try:
                kind, value = chunks.get(
                    timeout=FIRST_CHUNK_TIMEOUT
                )
            except queue.Empty:
                cancelled.set()
                raise TimeoutError(
                    "Gemini no respondió en los primeros "
                    f"{FIRST_CHUNK_TIMEOUT} segundos. "
                    "Volvé a capturar para intentar nuevamente."
                ) from None

            while kind != "done":
                if kind == "error":
                    raise value

                yield value

                kind, value = chunks.get()

        finally:
            cancelled.set()
