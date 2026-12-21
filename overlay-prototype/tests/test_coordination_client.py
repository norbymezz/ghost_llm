
from __future__ import annotations

import json
import logging
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from orchestrator.coordination_client import (
    CoordinationClient,
    CoordinationClientError,
    CoordinationConnectionError,
    CoordinationHTTPError,
)
from orchestrator.interaction_trace import (
    reset_interaction_id,
    set_interaction_id,
)


class FakeHandler(BaseHTTPRequestHandler):
    requests = []

    def log_message(self, format, *args):
        pass

    def _send(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        type(self).requests.append({
            "method": "GET",
            "path": self.path,
            "authorization": self.headers.get("Authorization"),
        })

        if self.path == "/health":
            self._send(200, {"status": "ok"})
        elif self.path in (
            "/v1/sessions/session-1",
            "/v1/sessions/session%2Fwith%20spaces",
        ):
            self._send(200, {"session_id": "session-1"})
        elif self.path == "/v1/sessions/session-1/requests/request-1":
            self._send(200, {"request_id": "request-1"})
        elif self.path == (
            "/v1/sessions/session-1/requests/request-1/execution"
        ):
            self._send(200, {
                "request_id": "request-1",
                "status": "executing",
                "run_id": "run-1",
            })
        elif self.path == "/v1/sessions/session-1/consents":
            self._send(200, {"consents": []})
        else:
            self._send(404, {
                "error": {
                    "code": "not_found",
                    "message": "Resource not found.",
                    "details": None,
                }
            })

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else b""

        type(self).requests.append({
            "method": "POST",
            "path": self.path,
            "authorization": self.headers.get("Authorization"),
            "body": json.loads(body.decode("utf-8")) if body else None,
        })

        if self.path == "/v1/sessions":
            self._send(201, {"session_id": "session-1"})
        elif self.path == "/v1/sessions/session-1/requests":
            self._send(201, {
                "request_id": "request-1",
                "text": json.loads(body.decode("utf-8"))["text"],
            })
        elif self.path == (
            "/v1/sessions/session-1/requests/request-1/responses"
        ):
            self._send(200, {
                "request_id": "request-1",
                "status": "awaiting_approval",
            })
        elif self.path == (
            "/v1/sessions/session-1/requests/request-1/approval"
        ):
            self._send(200, {
                "request_id": "request-1",
                "status": "approved",
            })
        elif self.path == (
            "/v1/sessions/session-1/requests/request-1/execution"
        ):
            self._send(202, {
                "request_id": "request-1",
                "run_id": "run-1",
                "status": "executing",
            })
        elif self.path == (
            "/v1/sessions/session-1/consents/consent-1/response"
        ):
            self._send(200, {
                "consent_request_id": "consent-1",
                "status": "approved",
            })
        elif self.path == (
            "/v1/sessions/session-1/requests/request-1/execution/cancellation"
        ):
            self._send(202, {
                "request_id": "request-1",
                "run_id": "run-1",
                "cancellation": "accepted",
            })
        elif self.path == (
            "/v1/sessions/session-1/requests/request-1/rejection"
        ):
            self._send(200, {
                "request_id": "request-1",
                "status": "rejected",
                "error_code": "plan_rejected",
            })
        else:
            self._send(404, {
                "error": {
                    "code": "not_found",
                    "message": "Resource not found.",
                    "details": None,
                }
            })


@pytest.fixture
def server():
    FakeHandler.requests = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), FakeHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()

    host, port = httpd.server_address
    yield f"http://{host}:{port}"

    httpd.shutdown()
    httpd.server_close()
    thread.join(timeout=2)


def test_health_does_not_require_token(server):
    client = CoordinationClient(server)

    assert client.health() == {"status": "ok"}
    assert FakeHandler.requests[-1]["authorization"] is None


def test_authenticated_requests_use_bearer_token(server):
    client = CoordinationClient(server, token="test-token")

    client.create_session()

    assert FakeHandler.requests[-1]["authorization"] == "Bearer test-token"


def test_create_session(server):
    client = CoordinationClient(server, token="test-token")

    assert client.create_session() == {"session_id": "session-1"}
    assert FakeHandler.requests[-1]["body"] == {}


def test_get_session(server):
    client = CoordinationClient(server, token="test-token")

    result = client.get_session("session-1")

    assert result["session_id"] == "session-1"


def test_submit_request(server):
    client = CoordinationClient(server, token="test-token")

    result = client.submit_request("session-1", "Crear un documento")

    assert result["text"] == "Crear un documento"
    assert FakeHandler.requests[-1]["body"] == {
        "text": "Crear un documento"
    }


def test_get_request(server):
    client = CoordinationClient(server, token="test-token")

    result = client.get_request("session-1", "request-1")

    assert result["request_id"] == "request-1"


def test_resource_ids_are_url_encoded(server):
    client = CoordinationClient(server, token="test-token")

    client.get_session("session/with spaces")

    assert FakeHandler.requests[-1]["path"] == (
        "/v1/sessions/session%2Fwith%20spaces"
    )


def test_empty_request_text_is_rejected(server):
    client = CoordinationClient(server, token="test-token")

    with pytest.raises(ValueError):
        client.submit_request("session-1", "   ")


def test_protected_endpoint_requires_token(server):
    client = CoordinationClient(server)

    with pytest.raises(CoordinationClientError):
        client.create_session()


def test_http_errors_are_translated(server):
    client = CoordinationClient(server, token="test-token")

    with pytest.raises(CoordinationHTTPError) as captured:
        client.get_session("missing")

    assert captured.value.status == 404
    assert captured.value.code == "not_found"
    assert captured.value.message == "Resource not found."


def test_connection_errors_are_translated():
    client = CoordinationClient(
        "http://127.0.0.1:1",
        token="test-token",
        timeout=0.2,
    )

    with pytest.raises(CoordinationConnectionError):
        client.health()

def test_respond_to_request(server):
    client = CoordinationClient(server, token="test-token")

    result = client.respond_to_request(
        "session-1", "request-1", "El nombre es Informe"
    )

    assert result["status"] == "awaiting_approval"
    request = FakeHandler.requests[-1]
    assert request["method"] == "POST"
    assert request["body"] == {"text": "El nombre es Informe"}


def test_respond_to_request_rejects_empty_text(server):
    client = CoordinationClient(server, token="test-token")

    with pytest.raises(ValueError):
        client.respond_to_request("session-1", "request-1", "  ")


def test_approve_request(server):
    client = CoordinationClient(server, token="test-token")

    result = client.approve_request("session-1", "request-1")

    assert result["status"] == "approved"
    assert FakeHandler.requests[-1]["body"] == {}


def test_start_execution(server):
    client = CoordinationClient(server, token="test-token")

    result = client.start_execution("session-1", "request-1")

    assert result == {
        "request_id": "request-1",
        "run_id": "run-1",
        "status": "executing",
    }


def test_refresh_execution(server):
    client = CoordinationClient(server, token="test-token")

    result = client.refresh_execution("session-1", "request-1")

    assert result["status"] == "executing"
    assert FakeHandler.requests[-1]["method"] == "GET"


def test_get_consents(server):
    client = CoordinationClient(server, token="test-token")

    result = client.get_consents("session-1")

    assert result == {"consents": []}


def test_respond_to_consent(server):
    client = CoordinationClient(server, token="test-token")

    result = client.respond_to_consent(
        "session-1", "consent-1", "approved"
    )

    assert result["status"] == "approved"
    assert FakeHandler.requests[-1]["body"] == {
        "decision": "approved"
    }


@pytest.mark.parametrize("decision", ["invalid", "", "approve"])
def test_respond_to_consent_rejects_invalid_decision(server, decision):
    client = CoordinationClient(server, token="test-token")

    with pytest.raises(ValueError):
        client.respond_to_consent(
            "session-1", "consent-1", decision
        )

def test_cancel_execution(server):
    client = CoordinationClient(server, token="test-token")

    result = client.cancel_execution("session-1", "request-1")

    assert result == {
        "request_id": "request-1",
        "run_id": "run-1",
        "cancellation": "accepted",
    }

    request = FakeHandler.requests[-1]
    assert request["method"] == "POST"
    assert request["path"] == (
        "/v1/sessions/session-1/requests/request-1/execution/cancellation"
    )
    assert request["body"] == {}
    assert request["authorization"] == "Bearer test-token"

def test_reject_request(server):
    client = CoordinationClient(server, token="test-token")

    result = client.reject_request("session-1", "request-1")

    assert result == {
        "request_id": "request-1",
        "status": "rejected",
        "error_code": "plan_rejected",
    }

    request = FakeHandler.requests[-1]
    assert request["method"] == "POST"
    assert request["path"] == (
        "/v1/sessions/session-1/requests/request-1/rejection"
    )
    assert request["body"] == {}
    assert request["authorization"] == "Bearer test-token"

def test_http_logs_include_interaction_id_and_payload_without_token(server, caplog):
    caplog.set_level(logging.INFO, logger="orchestrator.coordination_client")
    client = CoordinationClient(server, token="secret-test-token")
    trace_token = set_interaction_id("interaction-123")

    try:
        client.submit_request("session-1", "Guardar en D:\\salida\\ventas.pptx")
    finally:
        reset_interaction_id(trace_token)

    messages = [record.getMessage() for record in caplog.records]

    assert any(
        "HTTP_REQUEST interaction_id=interaction-123" in message
        and "Guardar en D:\\\\salida\\\\ventas.pptx" in message
        for message in messages
    )
    assert any(
        "HTTP_RESPONSE interaction_id=interaction-123" in message
        and "status=201" in message
        for message in messages
    )
    assert "secret-test-token" not in caplog.text
