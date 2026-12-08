from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from orchestrator.bridge import (
    OverlayConfig,
    OvState,
    OvHotkeyId,
)
from orchestrator.capture_types import OcrResult
from orchestrator.pipeline import OverlayPipeline


class FakeBridge:
    def __init__(self):
        self.capture_calls = []
        self.statuses = []
        self.text_updates = []

    def set_status(self, text):
        self.statuses.append(text)

    def capture_region(self, x, y, width, height, buffer):
        self.capture_calls.append((x, y, width, height))
        required = width * height * 4
        buffer[:required] = b"\x01" * required
        return required

    def set_position(self, x, y):
        pass

    def set_size(self, width, height):
        pass

    def set_text(self, text, state):
        self.text_updates.append((text, state))


class FakeOcr:
    def __init__(self):
        self.frames = []

    def recognize(self, frame):
        self.frames.append(frame)
        return OcrResult(text="Texto reconocido")


def make_pipeline(on_capture=None, ocr_engine=None):
    return OverlayPipeline(
        overlay_cfg=OverlayConfig(
            x=120,
            y=90,
            width=400,
            height=200,
        ),
        on_capture=on_capture,
        ocr_engine=ocr_engine,
    )


def test_capture_uses_initial_overlay_geometry():
    pipeline = make_pipeline()
    bridge = FakeBridge()

    pipeline._run_capture_job(bridge)

    assert bridge.capture_calls == [(120, 90, 400, 200)]


def test_capture_uses_overlay_position_after_movement():
    pipeline = make_pipeline()
    bridge = FakeBridge()

    pipeline._handle_hotkey(bridge, OvHotkeyId.MOVE_RIGHT)
    pipeline._handle_hotkey(bridge, OvHotkeyId.MOVE_DOWN)

    pipeline._run_capture_job(bridge)

    assert bridge.capture_calls == [(130, 100, 400, 200)]


def test_capture_uses_overlay_size_after_resize():
    pipeline = make_pipeline()
    bridge = FakeBridge()

    pipeline._handle_hotkey(bridge, OvHotkeyId.RESIZE_INCREASE)

    pipeline._run_capture_job(bridge)

    assert bridge.capture_calls == [(120, 90, 440, 225)]


def test_capture_frame_and_callback_receive_same_geometry():
    callback_calls = []
    ocr = FakeOcr()

    def on_capture(x, y, width, height, buffer, written):
        callback_calls.append((x, y, width, height, written))

    pipeline = make_pipeline(
        on_capture=on_capture,
        ocr_engine=ocr,
    )
    bridge = FakeBridge()

    pipeline._handle_hotkey(bridge, OvHotkeyId.MOVE_LEFT)
    pipeline._handle_hotkey(bridge, OvHotkeyId.RESIZE_INCREASE)

    pipeline._run_capture_job(bridge)

    expected_geometry = (110, 90, 440, 225)

    assert bridge.capture_calls == [expected_geometry]
    assert callback_calls[0][:4] == expected_geometry

    frame = ocr.frames[0]
    assert (
        frame.x,
        frame.y,
        frame.width,
        frame.height,
    ) == expected_geometry

    assert frame.written == 440 * 225 * 4
    assert len(frame.buffer) == frame.written


def test_capture_buffer_grows_after_overlay_resize():
    pipeline = make_pipeline()
    bridge = FakeBridge()
    pipeline._capture_buf = bytearray(100 * 100 * 4)

    pipeline._handle_hotkey(bridge, OvHotkeyId.RESIZE_INCREASE)
    pipeline._run_capture_job(bridge)

    assert len(pipeline._capture_buf) >= 440 * 225 * 4
