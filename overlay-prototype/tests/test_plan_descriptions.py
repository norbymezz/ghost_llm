from __future__ import annotations

from types import SimpleNamespace

import pytest

from orchestrator.coordination_client import CoordinationProtocolError
from orchestrator.interaction_controller import InteractionController
from orchestrator.pipeline_audio import _format_interaction_state


def valid_plan_description():
    return {
        "operations": [
            {
                "operation": "create_slide_from_text",
                "description": "Create a PowerPoint slide from text.",
                "parameters": [
                    {
                        "name": "input_path",
                        "data_type": "string",
                        "required": True,
                        "description": "Path to the source text file.",
                    }
                ],
            }
        ]
    }


def test_state_preserves_backend_plan_description():
    controller = InteractionController(None)
    description = valid_plan_description()

    request = {
        "request_id": "r1",
        "status": "awaiting_approval",
        "plan": {
            "plan_id": "p1",
            "operations": [],
        },
        "plan_description": description,
    }

    state = controller._build_state(request, "s1")

    assert state.plan_descriptions == tuple(description["operations"])
    assert state.plan == request["plan"]


@pytest.mark.parametrize(
    "description",
    [
        [],
        {},
        {"operations": "invalid"},
        {"operations": [None]},
        {
            "operations": [
                {
                    "operation": "create_slide_from_text",
                    "description": "Create slide",
                    "parameters": [
                        {
                            "name": "input_path",
                            "data_type": "string",
                            "required": "yes",
                            "description": "Source file",
                        }
                    ],
                }
            ]
        },
    ],
)
def test_invalid_plan_description_is_rejected(description):
    controller = InteractionController(None)

    request = {
        "request_id": "r1",
        "status": "awaiting_approval",
        "plan": {"plan_id": "p1", "operations": []},
        "plan_description": description,
    }

    with pytest.raises(CoordinationProtocolError):
        controller._build_state(request, "s1")


def test_format_uses_functional_operation_id_and_plan_parameter_values():
    state = SimpleNamespace(
        status="awaiting_approval",
        question=None,
        missing_parameters=(),
        requires_approval=True,
        plan={
            "operations": [
                {
                    "id": "operation-1",
                    "operation": "create_slide_from_text",
                    "parameters": {
                        "input_path": "source.txt",
                    },
                }
            ]
        },
        plan_descriptions=tuple(
            valid_plan_description()["operations"]
        ),
        requires_consent=False,
        pending_consents=(),
        terminal=False,
    )

    result = _format_interaction_state(state)

    assert "Create a PowerPoint slide from text." in result
    assert "input_path = source.txt" in result
    assert "Path to the source text file." in result
    assert "El plan requiere aprobación." in result


def test_format_works_without_plan_descriptions():
    state = SimpleNamespace(
        status="awaiting_approval",
        question=None,
        missing_parameters=(),
        requires_approval=True,
        plan={
            "operations": [
                {
                    "id": "operation-1",
                    "operation": "create_slide_from_text",
                    "parameters": {
                        "input_path": "source.txt",
                    },
                }
            ]
        },
        plan_descriptions=(),
        requires_consent=False,
        pending_consents=(),
        terminal=False,
    )

    result = _format_interaction_state(state)

    assert "create_slide_from_text" in result
    assert "input_path = source.txt" in result
    assert "El plan requiere aprobación." in result
