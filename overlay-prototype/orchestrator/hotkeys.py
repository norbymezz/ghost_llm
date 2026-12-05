from __future__ import annotations

from typing import TYPE_CHECKING

from orchestrator.bridge import (
    OverlayBridge,
    OverlayBridgeError,
    OvHotkeyId,
)

if TYPE_CHECKING:
    from orchestrator.pipeline import PipelineConfig


def register_hotkeys(
    bridge: OverlayBridge,
    cfg: PipelineConfig,
) -> list[str]:
    """Register hotkeys independently and return descriptions of failures."""

    registrations = [
        ("Mostrar/ocultar", OvHotkeyId.TOGGLE_VISIBILITY, cfg.toggle_modifiers, cfg.toggle_vk),
        ("Capturar región", OvHotkeyId.CAPTURE_REGION, cfg.capture_modifiers, cfg.capture_vk),
        ("Limpiar texto", OvHotkeyId.CLEAR, cfg.clear_modifiers, cfg.clear_vk),
        ("Mover arriba", OvHotkeyId.MOVE_UP, cfg.move_modifiers, cfg.move_up_vk),
        ("Mover abajo", OvHotkeyId.MOVE_DOWN, cfg.move_modifiers, cfg.move_down_vk),
        ("Mover izquierda", OvHotkeyId.MOVE_LEFT, cfg.move_modifiers, cfg.move_left_vk),
        ("Mover derecha", OvHotkeyId.MOVE_RIGHT, cfg.move_modifiers, cfg.move_right_vk),
        ("Aumentar tamaño", OvHotkeyId.RESIZE_INCREASE, cfg.resize_modifiers, cfg.resize_increase_vk),
        ("Reducir tamaño", OvHotkeyId.RESIZE_DECREASE, cfg.resize_modifiers, cfg.resize_decrease_vk),
        ("Aumentar opacidad", OvHotkeyId.OPACITY_INCREASE, cfg.opacity_modifiers, cfg.opacity_increase_vk),
        ("Reducir opacidad", OvHotkeyId.OPACITY_DECREASE, cfg.opacity_modifiers, cfg.opacity_decrease_vk),
        ("Grabar/detener audio", OvHotkeyId.TOGGLE_AUDIO, cfg.audio_modifiers, cfg.audio_vk),
        ("Salir", OvHotkeyId.EXIT, cfg.exit_modifiers, cfg.exit_vk),
    ]

    failures: list[str] = []

    for label, hotkey_id, modifiers, virtual_key in registrations:
        try:
            bridge.register_hotkey(hotkey_id, modifiers, virtual_key)
        except OverlayBridgeError as error:
            detail = str(error)

            if "Win32 error=1409" in detail:
                detail += " (el atajo ya está registrado por otra aplicación)"

            failure = f"{label}: {detail}"
            failures.append(failure)
            print(f"No se pudo registrar el atajo — {failure}")

    return failures
