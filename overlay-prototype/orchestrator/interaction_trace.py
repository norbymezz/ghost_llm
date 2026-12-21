from __future__ import annotations

from contextvars import ContextVar, Token


_interaction_id: ContextVar[str | None] = ContextVar(
    "ghostllm_interaction_id",
    default=None,
)


def set_interaction_id(value: str) -> Token:
    """Set the correlation ID for the current interaction context."""
    return _interaction_id.set(value)


def reset_interaction_id(token: Token) -> None:
    """Restore the previous interaction correlation context."""
    _interaction_id.reset(token)


def get_interaction_id() -> str:
    """Return the current correlation ID, or '-' outside an interaction."""
    return _interaction_id.get() or "-"
