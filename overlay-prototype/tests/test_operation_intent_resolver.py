from types import SimpleNamespace

import pytest

from orchestrator.operation_intent_resolver import (
    IntentType,
    OperationIntentResolver,
)


@pytest.fixture
def resolver():
    return OperationIntentResolver()


def make_state(
    status,
    pending_consents=(),
    terminal=False,
    plan_approved=False,
):
    return SimpleNamespace(
        status=status,
        terminal=terminal,
        pending_consents=tuple(pending_consents),
        plan_approved=plan_approved,
    )


def test_new_request_without_current_state(resolver):
    intent = resolver.resolve("Abrir Word", None)

    assert intent.type is IntentType.NEW_REQUEST
    assert intent.text == "Abrir Word"


def test_new_request_after_terminal_request(resolver):
    state = make_state("completed", terminal=True)

    intent = resolver.resolve("Abrir PowerPoint", state)

    assert intent.type is IntentType.NEW_REQUEST


def test_parameter_response(resolver):
    state = make_state("awaiting_parameters")

    intent = resolver.resolve("Informe anual", state)

    assert intent.type is IntentType.RESPOND_TO_REQUEST
    assert intent.text == "Informe anual"


def test_yes_is_parameter_response_when_parameters_are_pending(resolver):
    state = make_state("awaiting_parameters")

    intent = resolver.resolve("Sí", state)

    assert intent.type is IntentType.RESPOND_TO_REQUEST
    assert intent.text == "Sí"


@pytest.mark.parametrize(
    "text",
    [
        "aprobar plan",
        "aprobar el plan",
        "APROBAR EL PLAN.",
    ],
)
def test_approve_plan(resolver, text):
    state = make_state("awaiting_approval")

    intent = resolver.resolve(text, state)

    assert intent.type is IntentType.APPROVE_PLAN


@pytest.mark.parametrize(
    "text",
    [
        "aprobar y ejecutar",
        "aprobar el plan y ejecutarlo",
    ],
)
def test_approve_and_start(resolver, text):
    state = make_state("awaiting_approval")

    intent = resolver.resolve(text, state)

    assert intent.type is IntentType.APPROVE_AND_START


def test_start_execution_requires_confirmed_approval(resolver):
    state = make_state("awaiting_approval", plan_approved=False)

    intent = resolver.resolve("ejecutar", state)

    assert intent.type is IntentType.NONE


def test_start_execution_after_confirmed_approval(resolver):
    state = make_state("awaiting_approval", plan_approved=True)

    intent = resolver.resolve("ejecutar", state)

    assert intent.type is IntentType.START_EXECUTION


def test_approve_is_rejected_without_pending_approval(resolver):
    state = make_state("executing")

    intent = resolver.resolve("aprobar el plan", state)

    assert intent.type is IntentType.NONE


def test_yes_does_not_approve_plan(resolver):
    state = make_state("awaiting_approval")

    intent = resolver.resolve("Sí", state)

    assert intent.type is IntentType.NONE


def test_refresh_status(resolver):
    state = make_state("executing")

    intent = resolver.resolve("¿Cómo va?", state)

    assert intent.type is IntentType.REFRESH_STATUS


def test_cancel_execution(resolver):
    state = make_state("executing")

    intent = resolver.resolve("cancelar ejecución", state)

    assert intent.type is IntentType.CANCEL_EXECUTION


def test_cancel_is_rejected_without_active_execution(resolver):
    state = make_state("awaiting_approval")

    intent = resolver.resolve("cancelar", state)

    assert intent.type is IntentType.NONE


def test_approve_single_pending_consent(resolver):
    consent = {"consent_request_id": "consent-1"}
    state = make_state("executing", [consent])

    intent = resolver.resolve("autorizo", state)

    assert intent.type is IntentType.APPROVE_CONSENT
    assert intent.consent_request_id == "consent-1"


def test_deny_single_pending_consent(resolver):
    consent = {"consent_request_id": "consent-1"}
    state = make_state("executing", [consent])

    intent = resolver.resolve("denegar", state)

    assert intent.type is IntentType.DENY_CONSENT
    assert intent.consent_request_id == "consent-1"


def test_consent_command_without_pending_consent_is_rejected(resolver):
    state = make_state("executing")

    intent = resolver.resolve("autorizo", state)

    assert intent.type is IntentType.NONE


def test_consent_command_is_ambiguous_with_multiple_pending_consents(
    resolver,
):
    consents = [
        {"consent_request_id": "consent-1"},
        {"consent_request_id": "consent-2"},
    ]
    state = make_state("executing", consents)

    intent = resolver.resolve("autorizo", state)

    assert intent.type is IntentType.NONE
    assert "varios consentimientos" in intent.reason


def test_unknown_expression_does_not_create_request_during_active_interaction(
    resolver,
):
    state = make_state("awaiting_approval")

    intent = resolver.resolve("Dale, hacelo", state)

    assert intent.type is IntentType.NONE


def test_empty_transcription(resolver):
    intent = resolver.resolve("   ", None)

    assert intent.type is IntentType.NONE

def test_yes_without_current_state_does_not_create_request(resolver):
    intent = resolver.resolve("Sí", None)

    assert intent.type is IntentType.NONE

def test_normalize_isolated_confirmation_words():
    resolver = OperationIntentResolver()

    assert resolver._normalize("NO") == "no"
    assert resolver._normalize("Dale.") == "dale"
    assert resolver._normalize("SÍ") == "si"

def test_start_execution_rejects_state_without_approval_information(resolver):
    state = SimpleNamespace(
        status="awaiting_approval",
        terminal=False,
        pending_consents=(),
    )

    intent = resolver.resolve("ejecutar", state)

    assert intent.type is IntentType.NONE

@pytest.mark.parametrize(
    "text",
    [
        "rechazá",
        "rechazá el plan",
        "rechazar",
        "rechazar el plan",
    ],
)
def test_reject_plan(resolver, text):
    state = make_state("awaiting_approval")

    intent = resolver.resolve(text, state)

    assert intent.type is IntentType.REJECT_PLAN


@pytest.mark.parametrize(
    "status",
    [
        "awaiting_parameters",
        "executing",
        "completed",
        None,
    ],
)
def test_reject_plan_requires_pending_approval(resolver, status):
    state = make_state(status) if status is not None else None

    intent = resolver.resolve("rechazá", state)

    assert intent.type is IntentType.NONE
