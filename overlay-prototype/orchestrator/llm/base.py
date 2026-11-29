from abc import ABC, abstractmethod


class ApiLlmClient(ABC):
    """Common interface for LLM providers."""

    @abstractmethod
    def generate(self, prompt: str) -> str:
        """Send a prompt and return the generated text."""
        raise NotImplementedError