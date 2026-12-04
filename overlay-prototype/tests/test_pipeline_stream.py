from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from orchestrator.bridge import OvState
from orchestrator.pipeline import OverlayPipeline


class FakeAudioCapture:
    def stop(self):
        return b"fake-wav"


class FakeSTT:
    def transcribe(self, audio_bytes, language="auto"):
        assert audio_bytes == b"fake-wav"
        assert language == "auto"
        return "Pregunta de prueba"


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

    def set_text(self, text, state):
        self.updates.append((text, state))


def test_audio_job_updates_overlay_progressively():
    pipeline = OverlayPipeline(
        audio_capture=FakeAudioCapture(),
        stt_client=FakeSTT(),
        llm_client=FakeLLM(),
    )
    bridge = FakeBridge()

    pipeline._run_audio_job(bridge)

    assert bridge.updates == [
        ("Hola", OvState.STREAMING),
        ("Hola mundo", OvState.STREAMING),
        ("Hola mundo!", OvState.STREAMING),
        ("Hola mundo!", OvState.IDLE),
    ]
