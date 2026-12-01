from abc import ABC, abstractmethod


class SpeechToTextClient(ABC):
    """Interface for audio transcription clients."""

    @abstractmethod
    def transcribe(self, audio_bytes: bytes, language: str = "auto") -> str:
        """Transcribe audio bytes and return the recognized text."""
        raise NotImplementedError
