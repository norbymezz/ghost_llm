import os

from google import genai
from google.genai import types

from orchestrator.stt.base import SpeechToTextClient


class GeminiSpeechToTextClient(SpeechToTextClient):
    """Gemini implementation of the speech-to-text interface."""

    def __init__(
        self,
        model: str = "gemini-3.5-flash-lite",
        api_key: str | None = None,
    ):
        if not model:
            raise ValueError("A Gemini model name is required.")

        api_key = api_key or os.getenv("GEMINI_API_KEY")

        if not api_key:
            raise RuntimeError("GEMINI_API_KEY environment variable is not set.")

        self._client = genai.Client(api_key=api_key)
        self._model = model

    def transcribe(self, audio_bytes: bytes, language: str = "auto") -> str:
        if not audio_bytes:
            raise ValueError("Audio data cannot be empty.")

        instructions = {
            "auto": (
                "Transcribe the audio literally in its original language. "
                "Do not translate. Return only the transcription."
            ),
            "es": (
                "Transcribe the audio literally in Spanish. "
                "Do not translate. Return only the transcription."
            ),
            "en": (
                "Transcribe the audio literally in English. "
                "Do not translate. Return only the transcription."
            ),
        }

        if language not in instructions:
            raise ValueError("Language must be 'auto', 'es' or 'en'.")

        response = self._client.models.generate_content(
            model=self._model,
            contents=[
                instructions[language],
                types.Part.from_bytes(
                    data=audio_bytes,
                    mime_type="audio/wav",
                ),
            ],
        )

        return response.text or ""
