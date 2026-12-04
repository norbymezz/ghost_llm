from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from orchestrator.bridge import OverlayBridgeError, OvHotkeyId
from orchestrator.pipeline import PipelineConfig, register_hotkeys


class FakeBridge:
    def __init__(self, failures: dict[OvHotkeyId, OverlayBridgeError] | None = None):
        self.failures = failures or {}
        self.registered: list[OvHotkeyId] = []

    def register_hotkey(self, hotkey_id, modifiers, virtual_key):
        self.registered.append(hotkey_id)
        error = self.failures.get(hotkey_id)
        if error is not None:
            raise error


def test_registration_continues_after_individual_failures():
    bridge = FakeBridge({
        OvHotkeyId.CAPTURE_REGION: OverlayBridgeError(
            -2, "Falló ov_register_hotkey (Win32 error=1409)"
        ),
        OvHotkeyId.OPACITY_DECREASE: OverlayBridgeError(
            -2, "Falló ov_register_hotkey (Win32 error=5)"
        ),
    })

    failures = register_hotkeys(bridge, PipelineConfig())

    assert len(bridge.registered) == 13
    assert bridge.registered[-1] == OvHotkeyId.EXIT
    assert len(failures) == 2
    assert any("Capturar región" in failure for failure in failures)
    assert any("ya está registrado por otra aplicación" in failure for failure in failures)
    assert any("Reducir opacidad" in failure for failure in failures)


def test_registration_returns_no_failures_when_all_hotkeys_register():
    bridge = FakeBridge()

    failures = register_hotkeys(bridge, PipelineConfig())

    assert len(bridge.registered) == 13
    assert failures == []
