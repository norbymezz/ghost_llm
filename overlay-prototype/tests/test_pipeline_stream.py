from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

from orchestrator.operation_mode import (
    DEACTIVATION_PHRASE,
    ACTIVATION_PHRASE,
    OperationMode,
)

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from orchestrator.bridge import OvState
from orchestrator.pipeline import OverlayPipeline


class FakeLLM:
    def generate_stream(self, prompt, system_context=None):
        assert prompt == "Pregunta de prueba"
        assert system_context is not None
        yield "Hola"
        yield " mundo"
        yield "!"


class FakeBridge:
    def __init__(self):
        self.updates = []
        self.statuses = []

    def set_text(self, text, state):
        self.updates.append((text, state))

    def set_status(self, text):
        self.statuses.append(text)

def test_transcription_worker_updates_overlay_progressively():
    pipeline = OverlayPipeline(llm_client=FakeLLM())
    bridge = FakeBridge()

    pipeline._utterance_queue.put("Pregunta de prueba")
    pipeline._utterance_queue.put(None)

    pipeline._run_transcription_worker(bridge)

    assert bridge.updates == [
        ("Hola", OvState.RESPONSE),
        ("Hola mundo", OvState.RESPONSE),
        ("Hola mundo!", OvState.RESPONSE),
        ("Hola mundo!", OvState.RESPONSE),
    ]

class FailingLLM:
    def generate_stream(self, prompt, system_context=None):
        raise RuntimeError("falló Gemini")


def test_transcription_worker_reports_llm_error_as_status():
    pipeline = OverlayPipeline(llm_client=FailingLLM())
    bridge = FakeBridge()

    pipeline._utterance_queue.put("Pregunta de prueba")
    pipeline._utterance_queue.put(None)

    pipeline._run_transcription_worker(bridge)

    assert bridge.updates == []
    assert bridge.statuses == ["Error LLM: falló Gemini"]

class RecordingLLM:
    def __init__(self):
        self.calls = []

    def generate_stream(self, prompt, system_context=None):
        self.calls.append(prompt)
        yield "Respuesta Gemini"


class FakeController:
    def __init__(self, start_error=None, submit_error=None):
        self.start_error = start_error
        self.submit_error = submit_error
        self.start_calls = 0
        self.submit_calls = []
        self.cancel_calls = 0
        self.session_id = None

    def start_session(self):
        self.start_calls += 1
        if self.start_error:
            raise self.start_error
        self.session_id = "session-1"
        return self.session_id

    def current_state(self):
        return None

    def get_consents(self):
        return ()

    def submit(self, text):
        self.submit_calls.append(text)

        if self.submit_error:
            raise self.submit_error

        return SimpleNamespace(
            status="awaiting_parameters",
            question="¿Cuál es el nombre del archivo?",
            missing_parameters=["filename"],
            requires_approval=False,
            requires_consent=False,
            pending_consents=(),
            terminal=False,
        )

def test_activation_creates_session_before_entering_operational_mode():
    llm = RecordingLLM()
    controller = FakeController()
    pipeline = OverlayPipeline(
        llm_client=llm,
        interaction_controller=controller,
    )
    bridge = FakeBridge()

    pipeline._utterance_queue.put(ACTIVATION_PHRASE)
    pipeline._utterance_queue.put(None)

    pipeline._run_transcription_worker(bridge)

    assert controller.start_calls == 1
    assert pipeline.operation_mode_detector.mode is OperationMode.OPERATIONAL
    assert llm.calls == []


def test_activation_without_controller_keeps_conversation_mode():
    llm = RecordingLLM()
    pipeline = OverlayPipeline(llm_client=llm)
    bridge = FakeBridge()

    pipeline._utterance_queue.put(ACTIVATION_PHRASE)
    pipeline._utterance_queue.put(None)

    pipeline._run_transcription_worker(bridge)

    assert pipeline.operation_mode_detector.mode is OperationMode.CONVERSATION
    assert llm.calls == []
    assert any("no disponible" in status for status in bridge.statuses)


def test_activation_failure_keeps_conversation_mode():
    llm = RecordingLLM()
    controller = FakeController(
        start_error=RuntimeError("backend no disponible")
    )
    pipeline = OverlayPipeline(
        llm_client=llm,
        interaction_controller=controller,
    )
    bridge = FakeBridge()

    pipeline._utterance_queue.put(ACTIVATION_PHRASE)
    pipeline._utterance_queue.put(None)

    pipeline._run_transcription_worker(bridge)

    assert controller.start_calls == 1
    assert pipeline.operation_mode_detector.mode is OperationMode.CONVERSATION
    assert llm.calls == []
    assert any("backend no disponible" in status for status in bridge.statuses)


def test_operational_utterance_is_sent_to_backend_not_gemini():
    llm = RecordingLLM()
    controller = FakeController()
    pipeline = OverlayPipeline(
        llm_client=llm,
        interaction_controller=controller,
    )
    controller.start_session()
    pipeline.operation_mode_detector.confirm_activation()
    bridge = FakeBridge()

    pipeline._utterance_queue.put("Crear una presentación")
    pipeline._utterance_queue.put(None)

    pipeline._run_transcription_worker(bridge)

    assert controller.submit_calls == ["Crear una presentación"]
    assert llm.calls == []
    assert any(
        "awaiting_parameters" in text
        for text, _ in bridge.updates
    )


def test_operational_backend_error_does_not_fall_back_to_gemini():
    llm = RecordingLLM()
    controller = FakeController(
        submit_error=RuntimeError("error HTTP")
    )
    pipeline = OverlayPipeline(
        llm_client=llm,
        interaction_controller=controller,
    )
    controller.start_session()
    pipeline.operation_mode_detector.confirm_activation()
    bridge = FakeBridge()

    pipeline._utterance_queue.put("Crear una presentación")
    pipeline._utterance_queue.put(None)

    pipeline._run_transcription_worker(bridge)

    assert controller.submit_calls == ["Crear una presentación"]
    assert llm.calls == []
    assert any("error HTTP" in status for status in bridge.statuses)
    assert pipeline.operation_mode_detector.mode is OperationMode.OPERATIONAL


def test_deactivation_does_not_submit_or_cancel_backend_operation():
    llm = RecordingLLM()
    controller = FakeController()
    pipeline = OverlayPipeline(
        llm_client=llm,
        interaction_controller=controller,
    )
    pipeline.operation_mode_detector.confirm_activation()
    bridge = FakeBridge()

    pipeline._utterance_queue.put(DEACTIVATION_PHRASE)
    pipeline._utterance_queue.put(None)

    pipeline._run_transcription_worker(bridge)

    assert pipeline.operation_mode_detector.mode is OperationMode.CONVERSATION
    assert controller.submit_calls == []
    assert controller.cancel_calls == 0
    assert llm.calls == []


def test_utterance_after_deactivation_returns_to_gemini():
    llm = RecordingLLM()
    controller = FakeController()
    pipeline = OverlayPipeline(
        llm_client=llm,
        interaction_controller=controller,
    )
    pipeline.operation_mode_detector.confirm_activation()
    bridge = FakeBridge()

    pipeline._utterance_queue.put(DEACTIVATION_PHRASE)
    pipeline._utterance_queue.put("Pregunta de prueba")
    pipeline._utterance_queue.put(None)

    pipeline._run_transcription_worker(bridge)

    assert llm.calls == ["Pregunta de prueba"]
    assert controller.submit_calls == []
    assert pipeline.operation_mode_detector.mode is OperationMode.CONVERSATION