
"""Detection and management of the operational interaction mode."""

from __future__ import annotations

import unicodedata
from enum import Enum


ACTIVATION_PHRASE = "manejador de office puedes venir"
DEACTIVATION_PHRASE = "office manager tomatelas"


class OperationMode(Enum):
    CONVERSATION = "conversation"
    OPERATIONAL = "operational"


class ModeAction(Enum):
    NONE = "none"
    ACTIVATED = "activated"
    DEACTIVATED = "deactivated"


class OperationModeDetector:
    def __init__(self) -> None:
        self._mode = OperationMode.CONVERSATION

    @property
    def mode(self) -> OperationMode:
        return self._mode

    def detect_final_utterance(self, text: str) -> ModeAction:
        """Detect a control phrase without changing the current mode."""
        normalized = self._normalize(text)

        if (
            self._mode is OperationMode.CONVERSATION
            and normalized == self._normalize(ACTIVATION_PHRASE)
        ):
            return ModeAction.ACTIVATED

        if (
            self._mode is OperationMode.OPERATIONAL
            and normalized == self._normalize(DEACTIVATION_PHRASE)
        ):
            return ModeAction.DEACTIVATED

        return ModeAction.NONE

    def confirm_activation(self) -> None:
        """Enter operational mode after the backend session is created."""
        self._mode = OperationMode.OPERATIONAL

    def confirm_deactivation(self) -> None:
        """Return to conversation mode without cancelling backend work."""
        self._mode = OperationMode.CONVERSATION

    
    @staticmethod
    def _normalize(text: str) -> str:
        normalized = unicodedata.normalize("NFKD", text.lower())

        chars = []
        for char in normalized:
            if unicodedata.combining(char):
                continue

            # La puntuación se convierte en espacios.
            if unicodedata.category(char).startswith("P"):
                chars.append(" ")
            else:
                chars.append(char)

        return " ".join("".join(chars).split())

