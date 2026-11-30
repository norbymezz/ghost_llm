from abc import ABC, abstractmethod


class AudioCapture(ABC):
    """Interface for audio capture sources."""

    @abstractmethod
    def start(self) -> None:
        """Start recording audio."""
        raise NotImplementedError

    @abstractmethod
    def stop(self) -> bytes:
        """Stop recording and return the captured audio as WAV bytes."""
        raise NotImplementedError
