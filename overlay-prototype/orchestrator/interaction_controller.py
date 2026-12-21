
from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from typing import Any

from orchestrator.coordination_client import (
    CoordinationClient,
    CoordinationProtocolError,
)


TERMINAL_STATUSES = frozenset({
    "completed",
    "failed",
    "cancelled",
    "rejected",
})


@dataclass(frozen=True)
class InteractionState:
    session_id: str
    request_id: str | None
    status: str | None
    question: str | None
    missing_parameters: tuple[str, ...]
    requires_parameters: bool
    requires_approval: bool
    plan_approved: bool
    terminal: bool
    request: dict[str, Any] | None
    plan: dict[str, Any] | None
    run_id: str | None
    error_code: str | None
    pending_consents: tuple[dict[str, Any], ...]
    requires_consent: bool
    plan_descriptions: tuple[dict[str, Any], ...] = ()


class ActiveRequestError(RuntimeError):
    """A request is already active in this session."""


class InvalidInteractionStateError(RuntimeError):
    """An operation is not valid in the current interaction state."""


class InteractionController:
    """Manages a backend session and its current interaction request."""

    def __init__(self, client: CoordinationClient):
        self._client = client
        self._session_id: str | None = None
        self._current_request: dict[str, Any] | None = None
        self._pending_consents: tuple[dict[str, Any], ...] = ()
        self._approved_request_id: str | None = None
        self._approved_plan_id: str | None = None
        self._lock = RLock()

    @property
    def session_id(self) -> str | None:
        return self._session_id

    def start_session(self) -> str:
        """Create the backend session once and reuse it afterwards."""
        with self._lock:
            if self._session_id is not None:
                return self._session_id

            result = self._client.create_session()
            session_id = result.get("session_id")

            if not isinstance(session_id, str) or not session_id:
                raise CoordinationProtocolError(
                    "Session response does not contain a valid session_id."
                )

            self._session_id = session_id
            return session_id

    def submit(self, text: str) -> InteractionState:
        """Submit a new request if the previous one is terminal."""
        with self._lock:
            session_id = self.start_session()

            if self._current_request is not None:
                current_state = self._build_state(
                    self._current_request,
                    session_id,
                    self._pending_consents,
                )

                if not current_state.terminal:
                    raise ActiveRequestError(
                        "The session already has an active request."
                    )

            result = self._client.submit_request(session_id, text)
            self._validate_request(result)

            self._current_request = result
            self._clear_approval()
            self._pending_consents = ()

            return self._build_state(result, session_id, self._pending_consents)

    def respond_to_request(self, text: str) -> InteractionState:
        """Respond to a request waiting for missing parameters."""
        with self._lock:
            session_id, request = self._require_current_request(
                "awaiting_parameters"
            )

            result = self._client.respond_to_request(
                session_id,
                request["request_id"],
                text,
            )
            self._validate_matching_request(result, request["request_id"])

            self._current_request = result
            self._clear_approval()

            return self._build_state(result, session_id, self._pending_consents)

    def approve_request(self) -> dict[str, Any]:
        """Explicitly approve the current plan without starting execution."""
        with self._lock:
            session_id, request = self._require_current_request(
                "awaiting_approval"
            )

            plan = request.get("plan")
            if not isinstance(plan, dict):
                raise CoordinationProtocolError(
                    "An approval request must contain a plan object."
                )

            result = self._client.approve_request(
                session_id,
                request["request_id"],
            )

            if not isinstance(result, dict):
                raise CoordinationProtocolError(
                    "Approval response must be a JSON object."
                )

            if result.get("request_id") != request["request_id"]:
                raise CoordinationProtocolError(
                    "Approval response contains a different request_id."
                )

            if result.get("status") != "approved":
                raise CoordinationProtocolError(
                    "Backend did not confirm plan approval."
                )

            plan_id = plan.get("plan_id")
            if not isinstance(plan_id, str) or not plan_id:
                raise CoordinationProtocolError(
                    "Current plan does not contain a valid plan_id."
                )

            if result.get("plan_id") != plan_id:
                raise CoordinationProtocolError(
                    "Approval response refers to a different plan."
                )

            self._approved_request_id = request["request_id"]
            self._approved_plan_id = plan_id

            return result

    def start_execution(self) -> dict[str, Any]:
        """Start execution of a previously approved plan."""
        with self._lock:
            session_id, request = self._require_current_request(
                "awaiting_approval"
            )

            request_id = request["request_id"]
            plan = request.get("plan")
            plan_id = plan.get("plan_id") if isinstance(plan, dict) else None

            if (
                self._approved_request_id != request_id
                or self._approved_plan_id != plan_id
            ):
                raise InvalidInteractionStateError(
                    "The current plan has not been approved in this session."
                )

            result = self._client.start_execution(
                session_id,
                request_id,
            )

            if not isinstance(result, dict):
                raise CoordinationProtocolError(
                    "Execution response must be a JSON object."
                )

            if result.get("request_id") != request_id:
                raise CoordinationProtocolError(
                    "Execution response contains a different request_id."
                )

            if result.get("status") != "executing":
                raise CoordinationProtocolError(
                    "Backend did not confirm execution start."
                )

            run_id = result.get("run_id")
            if not isinstance(run_id, str) or not run_id:
                raise CoordinationProtocolError(
                    "Execution response does not contain a valid run_id."
                )

            updated = dict(request)
            updated["status"] = "executing"
            updated["run_id"] = run_id
            self._current_request = updated

            return result

    def approve_and_start(self) -> dict[str, Any]:
        """Approve the current plan and then start its execution."""
        with self._lock:
            approval = self.approve_request()
            execution = self.start_execution()

            return {
                "approval": approval,
                "execution": execution,
            }

    def refresh(self) -> InteractionState:
        """Fetch the latest state of the current request."""
        with self._lock:
            session_id, request = self._require_current_request()

            result = self._client.get_request(
                session_id,
                request["request_id"],
            )
            self._validate_matching_request(result, request["request_id"])

            self._current_request = result

            if result["status"] != "awaiting_approval":
                self._clear_approval()

            return self._build_state(result, session_id, self._pending_consents)

    def refresh_execution(self) -> InteractionState:
        """Refresh an executing request from the Coordinator."""
        with self._lock:
            session_id, request = self._require_current_request(
                "executing"
            )

            result = self._client.refresh_execution(
                session_id,
                request["request_id"],
            )
            self._validate_matching_request(result, request["request_id"])

            self._current_request = result

            if result["status"] in TERMINAL_STATUSES:
                self._clear_approval()

            return self._build_state(result, session_id, self._pending_consents)

    def get_consents(self) -> tuple[dict[str, Any], ...]:
        """Retrieve consent requests currently pending in the backend."""
        with self._lock:
            session_id = self._require_session()

            result = self._client.get_consents(session_id)
            if not isinstance(result, dict):
                raise CoordinationProtocolError(
                    "Consent response must be a JSON object."
                )

            consents = result.get("consents")
            if not isinstance(consents, list):
                raise CoordinationProtocolError(
                    "Consent response must contain a consents list."
                )

            for consent in consents:
                self._validate_consent(consent)

            self._pending_consents = tuple(consents)
            return self._pending_consents

    def respond_to_consent(
        self,
        consent_request_id: str,
        decision: str,
    ) -> dict[str, Any]:
        """Explicitly approve or deny a pending consent request."""
        with self._lock:
            session_id = self._require_session()

            if decision not in {"approved", "denied"}:
                raise ValueError(
                    "Consent decision must be 'approved' or 'denied'."
                )

            if not any(
                consent["consent_request_id"] == consent_request_id
                for consent in self._pending_consents
            ):
                raise InvalidInteractionStateError(
                    "The consent request is not pending in the current state."
                )

            result = self._client.respond_to_consent(
                session_id,
                consent_request_id,
                decision,
            )

            if not isinstance(result, dict):
                raise CoordinationProtocolError(
                    "Consent decision response must be a JSON object."
                )

            if result.get("consent_request_id") != consent_request_id:
                raise CoordinationProtocolError(
                    "Consent response contains a different consent_request_id."
                )

            self.get_consents()
            return result

    def reject_request(self) -> InteractionState:
        """Reject the current pending plan without starting or cancelling execution."""
        with self._lock:
            session_id, request = self._require_current_request(
                "awaiting_approval"
            )

            if not isinstance(request.get("plan"), dict):
                raise CoordinationProtocolError(
                    "A rejection request must contain a plan object."
                )

            result = self._client.reject_request(
                session_id,
                request["request_id"],
            )

            self._validate_matching_request(
                result,
                request["request_id"],
            )

            if result.get("status") != "rejected":
                raise CoordinationProtocolError(
                    "Backend did not confirm plan rejection."
                )

            if result.get("error_code") != "plan_rejected":
                raise CoordinationProtocolError(
                    "Backend returned an invalid rejection error_code."
                )

            self._current_request = result
            self._clear_approval()

            return self._build_state(
                result,
                session_id,
                self._pending_consents,
            )

    def cancel_execution(self) -> dict[str, Any]:
        """Request cancellation without assuming it has completed."""
        with self._lock:
            session_id, request = self._require_current_request(
                "executing"
            )

            result = self._client.cancel_execution(
                session_id,
                request["request_id"],
            )

            if not isinstance(result, dict):
                raise CoordinationProtocolError(
                    "Cancellation response must be a JSON object."
                )

            if result.get("request_id") != request["request_id"]:
                raise CoordinationProtocolError(
                    "Cancellation response contains a different request_id."
                )

            if result.get("cancellation") != "accepted":
                raise CoordinationProtocolError(
                    "Backend did not confirm cancellation acceptance."
                )

            return result

    def current_state(self) -> InteractionState | None:
        """Return the last known state without making an HTTP request."""
        with self._lock:
            if self._session_id is None or self._current_request is None:
                return None

            return self._build_state(
                self._current_request,
                self._session_id,
                self._pending_consents,
            )

    def _require_session(self) -> str:
        if self._session_id is None:
            raise InvalidInteractionStateError(
                "No backend session has been started."
            )
        return self._session_id

    def _require_current_request(
        self,
        expected_status: str | None = None,
    ) -> tuple[str, dict[str, Any]]:
        session_id = self._require_session()

        if self._current_request is None:
            raise InvalidInteractionStateError(
                "There is no current request."
            )

        request = self._current_request

        if (
            expected_status is not None
            and request["status"] != expected_status
        ):
            raise InvalidInteractionStateError(
                f"Operation requires status {expected_status!r}; "
                f"current status is {request['status']!r}."
            )

        return session_id, request

    def _clear_approval(self) -> None:
        self._approved_request_id = None
        self._approved_plan_id = None

    @staticmethod
    def _validate_request(payload: dict[str, Any]) -> None:
        if not isinstance(payload, dict):
            raise CoordinationProtocolError(
                "Request response must be a JSON object."
            )

        request_id = payload.get("request_id")
        status = payload.get("status")

        if not isinstance(request_id, str) or not request_id:
            raise CoordinationProtocolError(
                "Request response does not contain a valid request_id."
            )

        if not isinstance(status, str) or not status:
            raise CoordinationProtocolError(
                "Request response does not contain a valid status."
            )

    @classmethod
    def _validate_matching_request(
        cls,
        payload: dict[str, Any],
        request_id: str,
    ) -> None:
        cls._validate_request(payload)

        if payload["request_id"] != request_id:
            raise CoordinationProtocolError(
                "Backend returned a different request_id."
            )

    @staticmethod
    def _validate_consent(consent: Any) -> None:
        if not isinstance(consent, dict):
            raise CoordinationProtocolError(
                "Each consent must be a JSON object."
            )

        consent_id = consent.get("consent_request_id")
        if not isinstance(consent_id, str) or not consent_id:
            raise CoordinationProtocolError(
                "Consent does not contain a valid consent_request_id."
            )

    def _build_state(
        self,
        request: dict[str, Any],
        session_id: str,
        pending_consents: tuple[dict[str, Any], ...] = (),
    ) -> InteractionState:
        self._validate_request(request)

        status = request["status"]
        missing = request.get("missing_parameters") or []

        if not isinstance(missing, (list, tuple)):
            raise CoordinationProtocolError(
                "missing_parameters must be a list."
            )

        if not all(isinstance(item, str) for item in missing):
            raise CoordinationProtocolError(
                "missing_parameters must contain strings."
            )

        question = request.get("question")
        if question is not None and not isinstance(question, str):
            raise CoordinationProtocolError(
                "question must be a string or null."
            )

        plan = request.get("plan")
        if plan is not None and not isinstance(plan, dict):
            raise CoordinationProtocolError(
                "plan must be an object or null."
            )

        plan_id = plan.get("plan_id") if isinstance(plan, dict) else None

        plan_approved = (
            status == "awaiting_approval"
            and self._approved_request_id == request["request_id"]
            and isinstance(plan_id, str)
            and bool(plan_id)
            and self._approved_plan_id == plan_id
        )

        run_id = request.get("run_id")
        if run_id is not None and not isinstance(run_id, str):
            raise CoordinationProtocolError(
                "run_id must be a string or null."
            )

        error_code = request.get("error_code")
        if error_code is not None and not isinstance(error_code, str):
            raise CoordinationProtocolError(
                "error_code must be a string or null."
            )

        plan_description = request.get("plan_description")
        descriptions: list[dict[str, Any]] = []

        if plan_description is not None:
            if not isinstance(plan_description, dict):
                raise CoordinationProtocolError(
                    "plan_description must be an object or null."
                )

            operations = plan_description.get("operations")
            if not isinstance(operations, list):
                raise CoordinationProtocolError(
                    "plan_description must contain an operations list."
                )

            for item in operations:
                if (
                    not isinstance(item, dict)
                    or not isinstance(item.get("operation"), str)
                    or not item["operation"]
                    or not isinstance(item.get("description"), str)
                    or not isinstance(item.get("parameters"), list)
                ):
                    raise CoordinationProtocolError(
                        "Invalid operation description."
                    )

                for parameter in item["parameters"]:
                    if (
                        not isinstance(parameter, dict)
                        or not isinstance(parameter.get("name"), str)
                        or not isinstance(parameter.get("data_type"), str)
                        or not isinstance(parameter.get("required"), bool)
                        or not isinstance(parameter.get("description"), str)
                    ):
                        raise CoordinationProtocolError(
                            "Invalid parameter description."
                        )

                descriptions.append(item)

        return InteractionState(
            session_id=session_id,
            request_id=request["request_id"],
            status=status,
            question=question,
            missing_parameters=tuple(missing),
            requires_parameters=status == "awaiting_parameters",
            requires_approval=status == "awaiting_approval",
            terminal=status in TERMINAL_STATUSES,
            request=request,
            plan=plan,
            run_id=run_id,
            error_code=error_code,
            pending_consents=pending_consents,
            requires_consent=bool(pending_consents),
            plan_approved=plan_approved,
            plan_descriptions=tuple(descriptions or ()),
        )
