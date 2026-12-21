
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from orchestrator.interaction_controller import (
    InvalidInteractionStateError,
)

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from orchestrator.coordination_client import CoordinationProtocolError
from orchestrator.interaction_controller import (
    ActiveRequestError,
    InteractionController,
)



class FakeClient:
    def __init__(self):
        self.created_sessions = 0
        self.submitted = []
        self.requests = {}
        self.next_request_id = 1
        self.consents = []
        self.calls = []

    def create_session(self):
        self.created_sessions += 1
        return {"session_id": "session-1"}

    def submit_request(self, session_id, text):
        self.calls.append(("submit_request", session_id, text))
        self.submitted.append((session_id, text))

        request_id = f"request-{self.next_request_id}"
        self.next_request_id += 1

        result = {
            "request_id": request_id,
            "session_id": session_id,
            "status": "awaiting_parameters",
            "question": "¿Cuál es el nombre?",
            "missing_parameters": ["name"],
            "plan": None,
            "run_id": None,
            "error_code": None,
        }
        self.requests[request_id] = result
        return result.copy()

    def get_request(self, session_id, request_id):
        self.calls.append(("get_request", session_id, request_id))
        return self.requests[request_id].copy()

    def respond_to_request(self, session_id, request_id, text):
        self.calls.append(("respond_to_request", session_id, request_id, text))

        result = self.requests[request_id].copy()
        result.update({
            "status": "awaiting_approval",
            "question": None,
            "missing_parameters": [],
            "plan": {
                "plan_id": "plan-1",
                "operations": [],
            },
        })
        self.requests[request_id] = result
        return result.copy()

    def approve_request(self, session_id, request_id):
        self.calls.append(("approve_request", session_id, request_id))
        return {
            "request_id": request_id,
            "plan_id": "plan-1",
            "status": "approved",
        }

    def start_execution(self, session_id, request_id):
        self.calls.append(("start_execution", session_id, request_id))

        result = self.requests[request_id].copy()
        result.update({
            "status": "executing",
            "run_id": "run-1",
        })
        self.requests[request_id] = result

        return {
            "request_id": request_id,
            "run_id": "run-1",
            "status": "executing",
        }

    def refresh_execution(self, session_id, request_id):
        self.calls.append(("refresh_execution", session_id, request_id))
        return self.requests[request_id].copy()

    def get_consents(self, session_id):
        self.calls.append(("get_consents", session_id))
        return {"consents": list(self.consents)}

    def respond_to_consent(self, session_id, consent_request_id, decision):
        self.calls.append((
            "respond_to_consent",
            session_id,
            consent_request_id,
            decision,
        ))
        self.consents = [
            item for item in self.consents
            if item["consent_request_id"] != consent_request_id
        ]
        return {
            "consent_request_id": consent_request_id,
            "status": decision,
        }

    def cancel_execution(self, session_id, request_id):
        self.calls.append(("cancel_execution", session_id, request_id))
        return {
            "request_id": request_id,
            "run_id": "run-1",
            "cancellation": "accepted",
        }

    def reject_request(self, session_id, request_id):
        self.calls.append(("reject_request", session_id, request_id))

        result = self.requests[request_id].copy()
        result.update({
            "status": "rejected",
            "error_code": "plan_rejected",
        })
        self.requests[request_id] = result

        return result.copy()


def test_start_session_creates_only_one_session():
    client = FakeClient()
    controller = InteractionController(client)

    first = controller.start_session()
    second = controller.start_session()

    assert first == "session-1"
    assert second == "session-1"
    assert client.created_sessions == 1


def test_submit_creates_session_and_request():
    client = FakeClient()
    controller = InteractionController(client)

    state = controller.submit("Crear un documento")

    assert state.session_id == "session-1"
    assert state.request_id == "request-1"
    assert state.status == "awaiting_parameters"
    assert state.requires_parameters is True
    assert state.requires_approval is False
    assert state.terminal is False
    assert state.missing_parameters == ("name",)
    assert client.submitted == [
        ("session-1", "Crear un documento")
    ]


def test_refresh_updates_request_state():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Crear un documento")

    client.requests["request-1"] = {
        "request_id": "request-1",
        "status": "awaiting_approval",
        "question": None,
        "missing_parameters": [],
        "plan": {"summary": "Crear documento"},
    }

    state = controller.refresh()

    assert state.status == "awaiting_approval"
    assert state.requires_parameters is False
    assert state.requires_approval is True
    assert state.terminal is False


def test_active_request_prevents_new_submission():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Primera solicitud")

    with pytest.raises(ActiveRequestError):
        controller.submit("Segunda solicitud")

    assert len(client.submitted) == 1


def test_terminal_request_allows_new_submission():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Primera solicitud")

    client.requests["request-1"] = {
        "request_id": "request-1",
        "status": "completed",
        "question": None,
        "missing_parameters": [],
    }

    controller.refresh()
    state = controller.submit("Segunda solicitud")

    assert state.request_id == "request-2"
    assert len(client.submitted) == 2


def test_current_state_does_not_call_backend():
    client = FakeClient()
    controller = InteractionController(client)

    assert controller.current_state() is None

    controller.submit("Crear documento")
    state = controller.current_state()

    assert state is not None
    assert state.request_id == "request-1"


def test_refresh_without_request_is_rejected():
    controller = InteractionController(FakeClient())

    with pytest.raises(RuntimeError):
        controller.refresh()


def test_invalid_request_response_is_rejected():
    client = FakeClient()
    controller = InteractionController(client)

    client.submit_request = lambda session_id, text: {
        "status": "awaiting_parameters"
    }

    with pytest.raises(CoordinationProtocolError):
        controller.submit("Crear documento")


def test_refresh_rejects_different_request_id():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Crear documento")

    client.get_request = lambda session_id, request_id: {
        "request_id": "another-request",
        "status": "completed",
    }

    with pytest.raises(CoordinationProtocolError):
        controller.refresh()


def test_respond_to_request_updates_existing_request():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Crear documento")
    state = controller.respond_to_request("El nombre es Informe")

    assert state.request_id == "request-1"
    assert state.status == "awaiting_approval"
    assert state.requires_approval is True
    assert state.plan["plan_id"] == "plan-1"

    assert client.calls[-1] == (
        "respond_to_request",
        "session-1",
        "request-1",
        "El nombre es Informe",
    )


def test_respond_to_request_rejects_wrong_state():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Crear documento")

    controller.respond_to_request("Informe")

    with pytest.raises(InvalidInteractionStateError):
        controller.respond_to_request("Otra respuesta")


def test_start_execution_requires_approval():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Crear documento")
    controller.respond_to_request("Informe")

    with pytest.raises(InvalidInteractionStateError):
        controller.start_execution()

    assert not any(
        call[0] == "start_execution"
        for call in client.calls
    )


def test_approve_and_start_calls_backend_in_order():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Crear documento")
    controller.respond_to_request("Informe")

    result = controller.approve_and_start()

    assert result["approval"]["status"] == "approved"
    assert result["execution"]["status"] == "executing"

    action_names = [
        call[0] for call in client.calls
        if call[0] in {"approve_request", "start_execution"}
    ]

    assert action_names == [
        "approve_request",
        "start_execution",
    ]

    state = controller.current_state()
    assert state.status == "executing"
    assert state.run_id == "run-1"


def test_approve_request_does_not_start_execution():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Crear documento")
    controller.respond_to_request("Informe")

    approval = controller.approve_request()

    assert approval["status"] == "approved"
    assert controller.current_state().status == "awaiting_approval"

    assert not any(
        call[0] == "start_execution"
        for call in client.calls
    )


def test_refresh_execution_updates_terminal_state():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Crear documento")
    controller.respond_to_request("Informe")
    controller.approve_and_start()

    client.requests["request-1"].update({
        "status": "completed",
        "run_id": "run-1",
    })

    state = controller.refresh_execution()

    assert state.status == "completed"
    assert state.terminal is True
    assert state.run_id == "run-1"


def test_get_consents_validates_and_stores_pending_consents():
    client = FakeClient()
    controller = InteractionController(client)
    controller.start_session()

    client.consents = [{
        "consent_request_id": "consent-1",
        "run_id": "run-1",
        "requirement_description": "Leer archivo",
        "effects": [],
    }]

    consents = controller.get_consents()

    assert len(consents) == 1
    assert consents[0]["consent_request_id"] == "consent-1"


def test_respond_to_consent_requires_pending_consent():
    client = FakeClient()
    controller = InteractionController(client)
    controller.start_session()

    with pytest.raises(InvalidInteractionStateError):
        controller.respond_to_consent("consent-1", "approved")

    assert not any(
        call[0] == "respond_to_consent"
        for call in client.calls
    )


def test_respond_to_consent_sends_explicit_decision():
    client = FakeClient()
    controller = InteractionController(client)
    controller.start_session()

    client.consents = [{
        "consent_request_id": "consent-1",
        "run_id": "run-1",
        "effects": [],
    }]

    controller.get_consents()
    result = controller.respond_to_consent("consent-1", "approved")

    assert result["status"] == "approved"
    assert client.consents == []

    assert client.calls[-2:] == [
        ("respond_to_consent", "session-1", "consent-1", "approved"),
        ("get_consents", "session-1"),
    ]


def test_cancel_execution_requests_cancellation():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Crear documento")
    controller.respond_to_request("Informe")
    controller.approve_and_start()

    result = controller.cancel_execution()

    assert result["cancellation"] == "accepted"

    assert client.calls[-1] == (
        "cancel_execution",
        "session-1",
        "request-1",
    )


def test_cancel_execution_rejects_wrong_state():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Crear documento")

    with pytest.raises(InvalidInteractionStateError):
        controller.cancel_execution()

def test_reject_request_updates_current_state():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Crear documento")
    controller.respond_to_request("Informe")

    state = controller.reject_request()

    assert state.status == "rejected"
    assert state.error_code == "plan_rejected"
    assert state.terminal is True

    assert client.calls[-1] == (
        "reject_request",
        "session-1",
        "request-1",
    )


def test_reject_request_rejects_wrong_state():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Crear documento")

    with pytest.raises(InvalidInteractionStateError):
        controller.reject_request()

    assert not any(
        call[0] == "reject_request"
        for call in client.calls
    )


def test_reject_request_clears_local_approval():
    client = FakeClient()
    controller = InteractionController(client)

    controller.submit("Crear documento")
    controller.respond_to_request("Informe")
    controller.approve_request()

    state = controller.reject_request()

    assert state.status == "rejected"
    assert state.plan_approved is False

def test_current_state_includes_pending_consents():
    client = FakeClient()
    controller = InteractionController(client)

    controller.start_session()
    controller.submit("Crear una presentación")

    client.consents = [{
        "consent_request_id": "consent-1",
        "requirement_description": "Leer el archivo de entrada",
    }]

    controller.get_consents()
    state = controller.current_state()

    assert state.requires_consent is True
    assert len(state.pending_consents) == 1
    assert state.pending_consents[0]["consent_request_id"] == "consent-1"