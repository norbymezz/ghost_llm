from abc import ABC, abstractmethod


class ApiLlmClient(ABC):
    """Common interface for LLM providers."""

    @abstractmethod
    def generate(self, prompt: str, system_context: str | None = None) -> str:
        """Send a prompt and return the generated text."""
        raise NotImplementedError