
from abc import ABC, abstractmethod
from collections.abc import Callable


class AudioCapture(ABC):
    """Interface for streaming audio capture sources."""

    @abstractmethod
    def start(self, on_audio_chunk: Callable[[bytes], None]) -> None:
        """Start recording and deliver audio chunks through the callback."""
        raise NotImplementedError

    @abstractmethod
    def stop(self) -> None:
        """Stop recording."""
        raise NotImplementedError
