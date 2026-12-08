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
        assert prompt == "Texto reconocido por OCR"
        assert system_context is not None
        yield "Respuesta"
        yield " de Gemini"


class FakeBridge:
    def __init__(self):
        self.updates = []
        self.statuses = []

    def set_text(self, text, state):
        self.updates.append((text, state))

    def set_status(self, text):
        self.statuses.append(text)


def test_ocr_worker_updates_overlay_progressively():
    pipeline = OverlayPipeline(llm_client=FakeLLM())
    bridge = FakeBridge()

    pipeline._ocr_queue.put("Texto reconocido por OCR")
    pipeline._ocr_queue.put(None)

    pipeline._run_ocr_worker(bridge)

    assert bridge.updates == [
        ("Respuesta", OvState.RESPONSE),
        ("Respuesta de Gemini", OvState.RESPONSE),
        ("Respuesta de Gemini", OvState.RESPONSE),
    ]
    assert bridge.statuses == []

class FailingLLM:
    def generate_stream(self, prompt, system_context=None):
        raise RuntimeError("falló Gemini")


def test_ocr_worker_reports_llm_error_as_status():
    pipeline = OverlayPipeline(llm_client=FailingLLM())
    bridge = FakeBridge()

    pipeline._ocr_queue.put("Texto reconocido por OCR")
    pipeline._ocr_queue.put(None)

    pipeline._run_ocr_worker(bridge)

    assert bridge.updates == []
    assert bridge.statuses == ["Error LLM: falló Gemini"]