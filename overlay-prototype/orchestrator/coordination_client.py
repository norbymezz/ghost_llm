
from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


class CoordinationClientError(Exception):
    """Base error for coordination client failures."""


class CoordinationConnectionError(CoordinationClientError):
    """The coordination server could not be reached."""


class CoordinationProtocolError(CoordinationClientError):
    """The server returned an invalid response."""


class CoordinationHTTPError(CoordinationClientError):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        details=None,
    ):
        self.status = status
        self.code = code
        self.message = message
        self.details = details
        super().__init__(f"HTTP {status} ({code}): {message}")


class CoordinationClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8780",
        token: str | None = None,
        timeout: float = 10.0,
    ):
        if not isinstance(base_url, str) or not base_url.strip():
            raise ValueError("base_url must be a non-empty URL.")

        parsed = urlsplit(base_url.strip())

        if (
            parsed.scheme not in ("http", "https")
            or not parsed.netloc
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("base_url must be a valid HTTP(S) URL.")

        if timeout <= 0:
            raise ValueError("timeout must be greater than zero.")

        self._base_url = base_url.strip().rstrip("/")
        self._token = token.strip() if token else ""
        self._timeout = timeout

    def health(self) -> dict:
        return self._request("GET", "/health", authenticated=False)

    def create_session(self) -> dict:
        return self._request("POST", "/v1/sessions", body={})

    def get_session(self, session_id: str) -> dict:
        session_id = self._quote_id(session_id)
        return self._request("GET", f"/v1/sessions/{session_id}")

    def submit_request(self, session_id: str, text: str) -> dict:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Request text must be a non-empty string.")

        session_id = self._quote_id(session_id)
        return self._request(
            "POST",
            f"/v1/sessions/{session_id}/requests",
            body={"text": text},
        )

    def get_request(self, session_id: str, request_id: str) -> dict:
        session_id = self._quote_id(session_id)
        request_id = self._quote_id(request_id)
        return self._request(
            "GET",
            f"/v1/sessions/{session_id}/requests/{request_id}",
        )

    @staticmethod
    def _quote_id(value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Resource ID must be a non-empty string.")
        return quote(value, safe="")

    def _request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        authenticated: bool = True,
    ) -> dict:
        if authenticated and not self._token:
            raise CoordinationClientError(
                "A backend authentication token is required."
            )

        headers = {
            "Accept": "application/json",
        }

        if authenticated:
            headers["Authorization"] = f"Bearer {self._token}"

        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"

        request = Request(
            url=f"{self._base_url}{path}",
            data=data,
            headers=headers,
            method=method,
        )

        try:
            with urlopen(request, timeout=self._timeout) as response:
                return self._decode_response(response.read())

        except HTTPError as exc:
            response_body = exc.read()
            error = self._decode_error(response_body)
            raise CoordinationHTTPError(
                status=exc.code,
                code=error["code"],
                message=error["message"],
                details=error["details"],
            ) from None

        except (URLError, TimeoutError, OSError) as exc:
            raise CoordinationConnectionError(
                f"Could not connect to coordination server: {exc}"
            ) from exc

    @staticmethod
    def _decode_response(body: bytes) -> dict:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CoordinationProtocolError(
                "Server returned invalid JSON."
            ) from exc

        if not isinstance(payload, dict):
            raise CoordinationProtocolError(
                "Server response must be a JSON object."
            )

        return payload

    @staticmethod
    def _decode_error(body: bytes) -> dict:
        try:
            payload = json.loads(body.decode("utf-8"))
            error = payload["error"]

            if not isinstance(error, dict):
                raise ValueError

            code = error["code"]
            message = error["message"]
            details = error.get("details")

            if not isinstance(code, str) or not isinstance(message, str):
                raise ValueError

            return {
                "code": code,
                "message": message,
                "details": details,
            }

        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
            KeyError,
            TypeError,
            ValueError,
        ):
            return {
                "code": "unknown_error",
                "message": "Server returned an unrecognized error response.",
                "details": None,
            }


    def respond_to_request(
        self,
        session_id: str,
        request_id: str,
        text: str,
    ) -> dict:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Response text must be a non-empty string.")

        session_id = self._quote_id(session_id)
        request_id = self._quote_id(request_id)

        return self._request(
            "POST",
            f"/v1/sessions/{session_id}/requests/{request_id}/responses",
            body={"text": text},
        )

    def approve_request(
        self,
        session_id: str,
        request_id: str,
    ) -> dict:
        session_id = self._quote_id(session_id)
        request_id = self._quote_id(request_id)

        return self._request(
            "POST",
            f"/v1/sessions/{session_id}/requests/{request_id}/approval",
            body={},
        )

    def start_execution(
        self,
        session_id: str,
        request_id: str,
    ) -> dict:
        session_id = self._quote_id(session_id)
        request_id = self._quote_id(request_id)

        return self._request(
            "POST",
            f"/v1/sessions/{session_id}/requests/{request_id}/execution",
            body={},
        )

    def refresh_execution(
        self,
        session_id: str,
        request_id: str,
    ) -> dict:
        session_id = self._quote_id(session_id)
        request_id = self._quote_id(request_id)

        return self._request(
            "GET",
            f"/v1/sessions/{session_id}/requests/{request_id}/execution",
        )

    def get_consents(self, session_id: str) -> dict:
        session_id = self._quote_id(session_id)

        return self._request(
            "GET",
            f"/v1/sessions/{session_id}/consents",
        )

    def respond_to_consent(
        self,
        session_id: str,
        consent_request_id: str,
        decision: str,
    ) -> dict:
        if decision not in {"approved", "denied"}:
            raise ValueError(
                "Consent decision must be 'approved' or 'denied'."
            )

        session_id = self._quote_id(session_id)
        consent_request_id = self._quote_id(consent_request_id)

        return self._request(
            "POST",
            f"/v1/sessions/{session_id}/consents/"
            f"{consent_request_id}/response",
            body={"decision": decision},
        )

    def cancel_execution(
        self,
        session_id: str,
        request_id: str,
    ) -> dict:
        session_id = self._quote_id(session_id)
        request_id = self._quote_id(request_id)

        return self._request(
            "POST",
            f"/v1/sessions/{session_id}/requests/{request_id}/execution/cancellation",
            body={},
        )