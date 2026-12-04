from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass
from typing import Callable

from orchestrator.bridge import (
    OverlayBridge,
    OverlayBridgeError,
    OverlayConfig,
    OvHotkeyId,
    OvState,
)

from orchestrator.audio.base import AudioCapture
from orchestrator.stt.base import SpeechToTextClient
from orchestrator.capture_types import CaptureFrame, FrameOcrEngine, OcrResult
from orchestrator.llm.base import ApiLlmClient

# Modificadores y teclas virtuales Win32
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
MOD_SHIFT = 0x0004

VK_F6 = 0x75
VK_F9 = 0x78
VK_F10 = 0x79
VK_UP = 0x26
VK_DOWN = 0x28
VK_LEFT = 0x25
VK_RIGHT = 0x27

VK_ADD = 0x6B
VK_SUBTRACT = 0x6D

VK_PRIOR = 0x21  # Page Up
VK_NEXT = 0x22   # Page Down

VK_F7 = 0x76
VK_F11 = 0x7A

OVERLAY_MOVE_STEP = 10
OVERLAY_RESIZE_WIDTH_STEP = 40
OVERLAY_RESIZE_HEIGHT_STEP = 25

OVERLAY_MIN_WIDTH = 160
OVERLAY_MIN_HEIGHT = 80

OVERLAY_OPACITY_STEP = 26  # aproximadamente 10 %
OVERLAY_MIN_ALPHA = 26  # aproximadamente 10 % de opacidad

CaptureHandler = Callable[[int, int, int, int, bytearray, int], None]


def register_hotkeys(bridge: OverlayBridge, cfg: PipelineConfig) -> list[str]:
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


@dataclass
class PipelineConfig:
    capture_x: int = 0
    capture_y: int = 0
    capture_width: int = 640
    capture_height: int = 360
    toggle_modifiers: int = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
    toggle_vk: int = VK_F6
    capture_modifiers: int = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
    capture_vk: int = VK_F9
    clear_modifiers: int = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
    clear_vk: int = VK_F10
    move_modifiers: int = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
    move_up_vk: int = VK_UP
    move_down_vk: int = VK_DOWN
    move_left_vk: int = VK_LEFT
    move_right_vk: int = VK_RIGHT

    resize_modifiers: int = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
    resize_increase_vk: int = VK_ADD
    resize_decrease_vk: int = VK_SUBTRACT

    opacity_modifiers: int = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
    opacity_increase_vk: int = VK_PRIOR
    opacity_decrease_vk: int = VK_NEXT

    audio_modifiers: int = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
    audio_vk: int = VK_F7
    exit_modifiers: int = MOD_CONTROL | MOD_ALT | MOD_SHIFT | MOD_NOREPEAT
    exit_vk: int = VK_F11
    system_context: str = (
        #"Respond to the user's input as a general-purpose assistant. "
        "You are an applicant for a data annotator position. "
        "Always reply in the same language as the user's input. "
        "Keep responses concise and focused using STAR method."
        "Use no more than 150 words. "
    )

    poll_timeout_s: float = 0.05


class OverlayPipeline:
    def __init__(
        self,
        overlay_cfg: OverlayConfig | None = None,
        pipeline_cfg: PipelineConfig | None = None,
        on_capture: CaptureHandler | None = None,
        ocr_engine: FrameOcrEngine | None = None,
        audio_capture: AudioCapture | None = None,
        stt_client: SpeechToTextClient | None = None,
        llm_client: ApiLlmClient | None = None,
    ) -> None:
        self.overlay_cfg = overlay_cfg or OverlayConfig(
            x=80,
            y=80,
            width=680,
            height=260,
            exclude_from_capture=True,
            topmost=True,
            click_through=False,
        )
        self.cfg = pipeline_cfg or PipelineConfig()
        self.on_capture = on_capture
        self.ocr_engine = ocr_engine
        self.audio_capture = audio_capture
        self.stt_client = stt_client
        self.llm_client = llm_client

        self._events: queue.Queue[int] = queue.Queue()
        self._stop_event = threading.Event()
        self._visible = True
        self._overlay_x = self.overlay_cfg.x
        self._overlay_y = self.overlay_cfg.y
        self._overlay_width = self.overlay_cfg.width
        self._overlay_height = self.overlay_cfg.height
        self._overlay_alpha = 255
        self._busy = False
        self._busy_lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._audio_recording = False
        self._audio_lock = threading.Lock()
        self._audio_worker: threading.Thread | None = None

        required_bytes = self.cfg.capture_width * self.cfg.capture_height * 4
        self._capture_buf = bytearray(required_bytes)

    def stop(self) -> None:
        self._stop_event.set()

    def _enqueue_hotkey(self, hotkey_id: int) -> None:
        if not self._stop_event.is_set():
            self._events.put_nowait(hotkey_id)

    def _wait_for_worker(self) -> None:
        worker = self._worker
        if worker is not None and worker.is_alive():
            worker.join()

    def _wait_for_audio_worker(self) -> None:
        worker = self._audio_worker
        if worker is not None and worker.is_alive():
            worker.join()

    def _run_capture_job(self, bridge: OverlayBridge) -> None:
        w = self.cfg.capture_width
        h = self.cfg.capture_height
        required = w * h * 4

        if len(self._capture_buf) < required:
            self._capture_buf = bytearray(required)

        try:
            if self._stop_event.is_set():
                return

            bridge.set_text(
                f"Capturando región ({self.cfg.capture_x}, {self.cfg.capture_y}, {w}x{h})...",
                OvState.STREAMING,
            )

            if self._stop_event.is_set():
                return

            t0 = time.perf_counter()
            written = bridge.capture_region(
                self.cfg.capture_x,
                self.cfg.capture_y,
                w,
                h,
                self._capture_buf,
            )
            capture_ts = time.perf_counter()
            elapsed_ms = (capture_ts - t0) * 1000.0

            if self._stop_event.is_set():
                return

            frame: CaptureFrame | None = None

            if self.ocr_engine is not None:
                frame = CaptureFrame(
                    x=self.cfg.capture_x,
                    y=self.cfg.capture_y,
                    width=w,
                    height=h,
                    buffer=bytes(memoryview(self._capture_buf)[:written]),
                    written=written,
                    timestamp=capture_ts,
                )

            if self._stop_event.is_set():
                return

            if self.on_capture is not None:
                self.on_capture(
                    self.cfg.capture_x,
                    self.cfg.capture_y,
                    w,
                    h,
                    self._capture_buf,
                    written,
                )

            if self._stop_event.is_set():
                return

            if self.ocr_engine is not None:
                assert frame is not None
                ocr_result: OcrResult = self.ocr_engine.recognize(frame)

                if self._stop_event.is_set():
                    return

                if ocr_result.error:
                    bridge.set_text(
                        f"OCR error: {ocr_result.error}",
                        OvState.IDLE,
                    )
                elif not ocr_result.text.strip():
                    bridge.set_text(
                        "OCR: sin texto detectado.",
                        OvState.IDLE,
                    )
                else:
                    bridge.set_text(ocr_result.text, OvState.IDLE)

                return

            bridge.set_text(
                f"Captura lista: {written} bytes en {elapsed_ms:.1f} ms.",
                OvState.IDLE,
            )

        except Exception as exc:
            if not self._stop_event.is_set():
                try:
                    bridge.set_text(f"Error de captura: {exc}", OvState.IDLE)
                except Exception:
                    pass
        finally:
            with self._busy_lock:
                self._busy = False

    def _run_audio_job(self, bridge: OverlayBridge) -> None:
        try:
            assert self.audio_capture is not None
            assert self.stt_client is not None
            assert self.llm_client is not None

            audio_bytes = self.audio_capture.stop()

            stt_started = time.perf_counter()
            transcription = self.stt_client.transcribe(
                audio_bytes,
                language="auto",
            )
            stt_elapsed_ms = (time.perf_counter() - stt_started) * 1000

            if transcription.strip():
                llm_started = time.perf_counter()
                first_chunk_ms = None
                chunks: list[str] = []

                for fragment in self.llm_client.generate_stream(
                    transcription,
                    system_context=self.cfg.system_context,
                ):
                    if self._stop_event.is_set():
                        break

                    if not fragment:
                        continue

                    if first_chunk_ms is None:
                        first_chunk_ms = (
                            time.perf_counter() - llm_started
                        ) * 1000

                    chunks.append(fragment)
                    bridge.set_text("".join(chunks), OvState.STREAMING)

                llm_elapsed_ms = (
                    time.perf_counter() - llm_started
                ) * 1000

                response = "".join(chunks)
                text = response.strip() or "El modelo no devolvió texto."

                first_chunk_info = (
                    f"{first_chunk_ms:.1f} ms"
                    if first_chunk_ms is not None
                    else "sin fragmentos"
                )

                print(
                    f"[LATENCIA] STT: {stt_elapsed_ms:.1f} ms | "
                    f"Primer fragmento Gemini: {first_chunk_info} | "
                    f"Gemini total: {llm_elapsed_ms:.1f} ms"
                )

            else:
                text = "No se detectó texto."

            if not self._stop_event.is_set():
                bridge.set_text(text, OvState.IDLE)

        except Exception as exc:
            if not self._stop_event.is_set():
                try:
                    bridge.set_text(
                        f"Error de audio/LLM: {exc}",
                        OvState.IDLE,
                    )
                except Exception:
                    pass
        finally:
            with self._audio_lock:
                self._audio_worker = None

    def _handle_hotkey(self, bridge: OverlayBridge, hotkey_id: int) -> None:
        if self._stop_event.is_set():
            return

        if hotkey_id == OvHotkeyId.TOGGLE_VISIBILITY:
            self._visible = not self._visible
            bridge.set_visible(self._visible)

        elif hotkey_id == OvHotkeyId.CAPTURE_REGION:
            with self._busy_lock:
                if self._busy:
                    return
                self._busy = True
                worker = threading.Thread(
                    target=self._run_capture_job,
                    args=(bridge,),
                )
                self._worker = worker

            try:
                worker.start()
            except RuntimeError:
                with self._busy_lock:
                    self._busy = False
                    self._worker = None
                raise

        elif hotkey_id == OvHotkeyId.TOGGLE_AUDIO:
            if self.audio_capture is None or self.stt_client is None:
                bridge.set_text(
                    "Audio no configurado.",
                    OvState.IDLE,
                )
                return

            with self._audio_lock:
                if self._audio_recording:
                    self._audio_recording = False

                    worker = threading.Thread(
                        target=self._run_audio_job,
                        args=(bridge,),
                        daemon=True,
                    )
                    self._audio_worker = worker

                    try:
                        worker.start()
                    except RuntimeError as exc:
                        self._audio_worker = None
                        try:
                            self.audio_capture.stop()
                        except Exception:
                            pass
                        bridge.set_text(
                            f"No se pudo iniciar la transcripción: {exc}",
                            OvState.IDLE,
                        )

                else:
                    if (
                        self._audio_worker is not None
                        and self._audio_worker.is_alive()
                    ):
                        bridge.set_text(
                            "Esperando la transcripción anterior...",
                            OvState.STREAMING,
                        )
                        return

                    try:
                        self.audio_capture.start()
                        self._audio_recording = True
                        bridge.set_text(
                            "Grabando audio... Ctrl+Alt+F7 para finalizar.",
                            OvState.STREAMING,
                        )
                    except Exception as exc:
                        bridge.set_text(
                            f"No se pudo iniciar la grabación: {exc}",
                            OvState.IDLE,
                        )

        elif hotkey_id == OvHotkeyId.CLEAR:
            bridge.set_text("", OvState.IDLE)

        elif hotkey_id == OvHotkeyId.EXIT:
            self.stop()

        elif hotkey_id == OvHotkeyId.MOVE_UP:
            y = self._overlay_y - OVERLAY_MOVE_STEP
            bridge.set_position(self._overlay_x, y)
            self._overlay_y = y

        elif hotkey_id == OvHotkeyId.MOVE_DOWN:
            y = self._overlay_y + OVERLAY_MOVE_STEP
            bridge.set_position(self._overlay_x, y)
            self._overlay_y = y

        elif hotkey_id == OvHotkeyId.MOVE_LEFT:
            x = self._overlay_x - OVERLAY_MOVE_STEP
            bridge.set_position(x, self._overlay_y)
            self._overlay_x = x

        elif hotkey_id == OvHotkeyId.MOVE_RIGHT:
            x = self._overlay_x + OVERLAY_MOVE_STEP
            bridge.set_position(x, self._overlay_y)
            self._overlay_x = x
        
        elif hotkey_id == OvHotkeyId.RESIZE_INCREASE:
            width = self._overlay_width + OVERLAY_RESIZE_WIDTH_STEP
            height = self._overlay_height + OVERLAY_RESIZE_HEIGHT_STEP
            bridge.set_size(width, height)
            self._overlay_width = width
            self._overlay_height = height

        elif hotkey_id == OvHotkeyId.RESIZE_DECREASE:
            width = max(
                OVERLAY_MIN_WIDTH,
                self._overlay_width - OVERLAY_RESIZE_WIDTH_STEP,
            )
            height = max(
                OVERLAY_MIN_HEIGHT,
                self._overlay_height - OVERLAY_RESIZE_HEIGHT_STEP,
            )
            bridge.set_size(width, height)
            self._overlay_width = width
            self._overlay_height = height

        elif hotkey_id == OvHotkeyId.OPACITY_INCREASE:
            alpha = min(255, self._overlay_alpha + OVERLAY_OPACITY_STEP)
            bridge.set_opacity(alpha)
            self._overlay_alpha = alpha

        elif hotkey_id == OvHotkeyId.OPACITY_DECREASE:
            alpha = max(OVERLAY_MIN_ALPHA, self._overlay_alpha - OVERLAY_OPACITY_STEP)
            bridge.set_opacity(alpha)
            self._overlay_alpha = alpha

    def run(self) -> None:
        self._stop_event.clear()

        with OverlayBridge(config=self.overlay_cfg) as bridge:
            bridge.register_hotkey_callback(self._enqueue_hotkey)

            hotkey_failures = register_hotkeys(bridge, self.cfg)

            bridge.set_visible(self._visible)
            if hotkey_failures:
                warning = "Inicio parcial: algunos atajos no están disponibles:\n" + "\n".join(
                    f"- {failure}" for failure in hotkey_failures
                )
                if any(failure.startswith("Salir:") for failure in hotkey_failures):
                    warning += "\nPara cerrar la aplicación, usá Ctrl+C en la consola."
                bridge.set_text(warning, OvState.ERROR)

            try:
                while not self._stop_event.is_set():
                    try:
                        hk_id = self._events.get(timeout=self.cfg.poll_timeout_s)
                    except queue.Empty:
                        continue
                    self._handle_hotkey(bridge, hk_id)
            except KeyboardInterrupt:
                self._stop_event.set()
            finally:
                self._stop_event.set()

                with self._audio_lock:
                    was_recording = self._audio_recording
                    self._audio_recording = False

                if was_recording and self.audio_capture is not None:
                    try:
                        self.audio_capture.stop()
                    except Exception as exc:
                        print(f"Error al detener el audio durante el cierre: {exc}")

                self._wait_for_worker()
                self._wait_for_audio_worker()
