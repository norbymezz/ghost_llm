"""Deterministic resolution of operational voice commands."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from enum import Enum
from typing import Any


class IntentType(Enum):
    NONE = "none"
    NEW_REQUEST = "new_request"
    RESPOND_TO_REQUEST = "respond_to_request"
    APPROVE_PLAN = "approve_plan"
    APPROVE_AND_START = "approve_and_start"
    START_EXECUTION = "start_execution"
    APPROVE_CONSENT = "approve_consent"
    DENY_CONSENT = "deny_consent"
    REFRESH_STATUS = "refresh_status"
    CANCEL_EXECUTION = "cancel_execution"
    REJECT_PLAN = "reject_plan"


@dataclass(frozen=True)
class OperationIntent:
    type: IntentType
    text: str | None = None
    consent_request_id: str | None = None
    reason: str | None = None


class OperationIntentResolver:
    """Resolve explicit operational commands using the current state."""

    _COMMANDS = {
        "approve_and_start": {
            "aprobar y ejecutar",
            "aprobar plan y ejecutar",
            "aprobar el plan y ejecutar",
            "aprobar el plan y ejecutarlo",
        },
        "approve": {
            "aprobar plan",
            "aprobar el plan",
        },
        "start": {
            "ejecutar",
            "ejecutar plan",
            "ejecutar el plan",
        },
        "approve_consent": {
            "autorizar",
            "autorizo",
        },
        "deny_consent": {
            "denegar",
            "deniego",
        },
        "refresh": {
            "estado",
            "consultar estado",
            "como va",
        },
        "cancel": {
            "cancelar",
            "cancelar ejecucion",
        },
        "reject": {
            "rechaza",
            "rechaza el plan",
            "rechazar",
            "rechazar el plan",
        },
    }

    def resolve(
        self,
        text: str,
        state: Any | None,
    ) -> OperationIntent:
        normalized = self._normalize(text)

        if not normalized:
            return self._none("La transcripción está vacía.")

        command = self._find_command(normalized)

        if command is not None:
            return self._resolve_command(command, state)

        if state is not None and state.status == "awaiting_parameters":
            return OperationIntent(
                IntentType.RESPOND_TO_REQUEST,
                text=text.strip(),
            )

        if state is None or state.terminal:
            if normalized in {
                "si",
                "no",
                "dale",
                "ok",
                "okay",
                "bueno",
                "de acuerdo",
            }:
                return self._none(
                    "La expresión aislada no identifica una operación."
                )

            return OperationIntent(
                IntentType.NEW_REQUEST,
                text=text.strip(),
            )

        return self._none(
            "La expresión no corresponde a una acción válida "
            "en el estado actual."
        )

    def _resolve_command(
        self,
        command: str,
        state: Any | None,
    ) -> OperationIntent:
        status = state.status if state is not None else None

        if command == "approve_and_start":
            if status == "awaiting_approval":
                return OperationIntent(IntentType.APPROVE_AND_START)
            return self._invalid_state("No hay un plan pendiente de aprobación.")

        if command == "approve":
            if status == "awaiting_approval":
                return OperationIntent(IntentType.APPROVE_PLAN)
            return self._invalid_state("No hay un plan pendiente de aprobación.")

        if command == "start":
            if (
                status == "awaiting_approval"
                and getattr(state, "plan_approved", False) is True
            ):
                return OperationIntent(IntentType.START_EXECUTION)

            return self._invalid_state(
                "El plan todavía no tiene una aprobación explícita confirmada."
            )

        if command in {"approve_consent", "deny_consent"}:
            consents = state.pending_consents if state is not None else ()

            if len(consents) != 1:
                if not consents:
                    return self._invalid_state(
                        "No hay un consentimiento pendiente."
                    )
                return self._none(
                    "Hay varios consentimientos pendientes; "
                    "no se puede determinar cuál responder."
                )

            consent_id = consents[0].get("consent_request_id")
            if not isinstance(consent_id, str) or not consent_id:
                return self._none(
                    "El consentimiento pendiente no tiene un identificador válido."
                )

            intent_type = (
                IntentType.APPROVE_CONSENT
                if command == "approve_consent"
                else IntentType.DENY_CONSENT
            )
            return OperationIntent(
                intent_type,
                consent_request_id=consent_id,
            )

        if command == "refresh":
            if state is None:
                return self._invalid_state(
                    "No hay una solicitud cuyo estado pueda consultarse."
                )
            return OperationIntent(IntentType.REFRESH_STATUS)

        if command == "cancel":
            if status == "executing":
                return OperationIntent(IntentType.CANCEL_EXECUTION)
            return self._invalid_state(
                "No hay una ejecución activa que pueda cancelarse."
            )

        if command == "reject":
            if status == "awaiting_approval":
                return OperationIntent(IntentType.REJECT_PLAN)
            return self._invalid_state(
                "No hay un plan pendiente de aprobación que pueda rechazarse."
            )

        return self._none("Comando no reconocido.")

    @classmethod
    def _find_command(cls, normalized: str) -> str | None:
        for command, phrases in cls._COMMANDS.items():
            if normalized in phrases:
                return command
        return None

    @staticmethod
    def _normalize(text: str) -> str:
        normalized = unicodedata.normalize("NFKD", text.lower())
        chars = []

        for char in normalized:
            if unicodedata.combining(char):
                continue

            if unicodedata.category(char).startswith("P"):
                chars.append(" ")
            else:
                chars.append(char)

        return " ".join("".join(chars).split())

    @staticmethod
    def _none(reason: str) -> OperationIntent:
        return OperationIntent(IntentType.NONE, reason=reason)

    @classmethod
    def _invalid_state(cls, reason: str) -> OperationIntent:
        return cls._none(reason)
