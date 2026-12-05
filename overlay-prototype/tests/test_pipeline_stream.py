from __future__ import annotations

import sys
from pathlib import Path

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