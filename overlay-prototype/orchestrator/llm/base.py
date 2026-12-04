from abc import ABC, abstractmethod
from collections.abc import Iterator


class ApiLlmClient(ABC):
    """Common interface for LLM providers."""

    @abstractmethod
    def generate(self, prompt: str, system_context: str | None = None) -> str:
        """Send a prompt and return the generated text."""
        raise NotImplementedError

    def generate_stream(
        self,
        prompt: str,
        system_context: str | None = None,
    ) -> Iterator[str]:
        """Yield generated text fragments.

        Default implementation preserves compatibility with clients
        that only implement generate().
        """
        yield self.generate(prompt, system_context)
