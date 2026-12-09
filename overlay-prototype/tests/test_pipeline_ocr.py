from __future__ import annotations

import sys
from pathlib import Path
import threading
import time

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

def test_ocr_and_transcription_workers_serialize_llm_requests():
    class ConcurrentLLM:
        def __init__(self):
            self.active = 0
            self.max_active = 0
            self.lock = threading.Lock()
            self.first_started = threading.Event()
            self.release_first = threading.Event()
            self.calls = []

        def generate_stream(self, prompt, system_context=None):
            with self.lock:
                self.active += 1
                self.max_active = max(self.max_active, self.active)
                self.calls.append(prompt)
                call_number = len(self.calls)

            try:
                if call_number == 1:
                    self.first_started.set()
                    assert self.release_first.wait(timeout=3)

                yield f"Respuesta a {prompt}"

            finally:
                with self.lock:
                    self.active -= 1

    llm = ConcurrentLLM()
    pipeline = OverlayPipeline(llm_client=llm)
    bridge = FakeBridge()

    pipeline._ocr_queue.put("Texto OCR")
    pipeline._ocr_queue.put(None)

    pipeline._utterance_queue.put("Pregunta de audio")
    pipeline._utterance_queue.put(None)

    ocr_thread = threading.Thread(
        target=pipeline._run_ocr_worker,
        args=(bridge,),
    )
    audio_thread = threading.Thread(
        target=pipeline._run_transcription_worker,
        args=(bridge,),
    )

    ocr_thread.start()
    assert llm.first_started.wait(timeout=3)

    audio_thread.start()
    time.sleep(0.1)

    with llm.lock:
        assert llm.max_active == 1
        assert len(llm.calls) == 1

    llm.release_first.set()

    ocr_thread.join(timeout=3)
    audio_thread.join(timeout=3)

    assert not ocr_thread.is_alive()
    assert not audio_thread.is_alive()
    assert llm.max_active == 1
    assert len(llm.calls) == 2
    assert set(llm.calls) == {"Texto OCR", "Pregunta de audio"}
