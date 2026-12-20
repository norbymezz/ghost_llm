from __future__ import annotations

import queue
import threading
from dataclasses import dataclass
from typing import Callable

from orchestrator.bridge import (
    OverlayBridge,
    OverlayConfig,
    OvHotkeyId,
    OvState,
)
from orchestrator.hotkeys import register_hotkeys
from orchestrator.audio.base import AudioCapture
from orchestrator.stt.gemini_live import GeminiLiveSpeechToTextClient
from orchestrator.capture_types import FrameOcrEngine
from orchestrator.llm.base import ApiLlmClient
from orchestrator.pipeline_audio import (
    handle_audio_hotkey,
    on_final_transcription,
    on_partial_transcription,
    run_audio_stop_job,
    run_transcription_worker,
    stop_live_audio,
)
from orchestrator.pipeline_capture import run_capture_job
from orchestrator.pipeline_ocr import run_ocr_worker
from orchestrator.interaction_controller import InteractionController
from orchestrator.operation_mode import OperationModeDetector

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
    audio_source: str = "system"
    vad_silence_duration_ms: int = 1500
    vad_aggressiveness: int = 2
    transcription_grace_ms: int = 1000


class OverlayPipeline:
    def __init__(
        self,
        overlay_cfg: OverlayConfig | None = None,
        pipeline_cfg: PipelineConfig | None = None,
        on_capture: CaptureHandler | None = None,
        ocr_engine: FrameOcrEngine | None = None,
        audio_capture: AudioCapture | None = None,
        stt_client: GeminiLiveSpeechToTextClient | None = None,
        llm_client: ApiLlmClient | None = None,
        interaction_controller: InteractionController | None = None,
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
        self.interaction_controller = interaction_controller
        self.operation_mode_detector = OperationModeDetector()

        self._events: queue.Queue[int] = queue.Queue()
        self._stop_event = threading.Event()
        self._visible = True
        self._overlay_x = self.overlay_cfg.x
        self._overlay_y = self.overlay_cfg.y
        self._overlay_width = self.overlay_cfg.width
        self._overlay_height = self.overlay_cfg.height
        self._overlay_geometry_lock = threading.Lock()
        self._overlay_alpha = 255
        self._busy = False
        self._busy_lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._audio_recording = False
        self._audio_lock = threading.Lock()
        self._audio_worker: threading.Thread | None = None
        self._utterance_queue: queue.Queue[str | None] = queue.Queue(maxsize=5)
        self._ocr_queue: queue.Queue[str | None] = queue.Queue(maxsize=5)
        self._ocr_worker: threading.Thread | None = None
        self._transcription_worker: threading.Thread | None = None
        self._llm_busy = threading.Event()
        self._response_lock = threading.Lock()
        self._utterance_lock = threading.Lock()
        self._pending_transcript_parts: list[str] = []
        self._vad = None
        self._vad_pcm_buffer = bytearray()
        self._vad_silence_ms = 0
        self._vad_speech_seen = False
        self._vad_flush_timer: threading.Timer | None = None
        self._vad_flush_token = None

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
        run_capture_job(self, bridge)

    def _get_overlay_geometry(self) -> tuple[int, int, int, int]:
        with self._overlay_geometry_lock:
            return (
                self._overlay_x,
                self._overlay_y,
                self._overlay_width,
                self._overlay_height,
            )

    # Delegaciones de audio: se conservan los nombres originales.
    def _on_partial_transcription(
        self,
        bridge: OverlayBridge,
        text: str,
    ) -> None:
        on_partial_transcription(self, bridge, text)

    def _on_final_transcription(self, text: str) -> None:
        on_final_transcription(self, text)

    def _run_transcription_worker(
        self,
        bridge: OverlayBridge,
    ) -> None:
        run_transcription_worker(self, bridge)

    def _run_ocr_worker(self, bridge: OverlayBridge) -> None:
        run_ocr_worker(self, bridge)

    def _stop_live_audio(self) -> None:
        stop_live_audio(self)

    def _run_audio_stop_job(self, bridge: OverlayBridge) -> None:
        run_audio_stop_job(self, bridge)

    def _handle_hotkey(self, bridge: OverlayBridge, hotkey_id: int) -> None:
        print(f"[HOTKEY] recibido: {hotkey_id}")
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
            handle_audio_hotkey(self, bridge)

        elif hotkey_id == OvHotkeyId.CLEAR:
            bridge.set_text("", OvState.IDLE)
            bridge.set_status("")

        elif hotkey_id == OvHotkeyId.EXIT:
            self.stop()

        elif hotkey_id == OvHotkeyId.MOVE_UP:
            with self._overlay_geometry_lock:
                y = self._overlay_y - OVERLAY_MOVE_STEP
                bridge.set_position(self._overlay_x, y)
                self._overlay_y = y

        elif hotkey_id == OvHotkeyId.MOVE_DOWN:
            with self._overlay_geometry_lock:
                y = self._overlay_y + OVERLAY_MOVE_STEP
                bridge.set_position(self._overlay_x, y)
                self._overlay_y = y

        elif hotkey_id == OvHotkeyId.MOVE_LEFT:
            with self._overlay_geometry_lock:
                x = self._overlay_x - OVERLAY_MOVE_STEP
                bridge.set_position(x, self._overlay_y)
                self._overlay_x = x

        elif hotkey_id == OvHotkeyId.MOVE_RIGHT:
            with self._overlay_geometry_lock:
                x = self._overlay_x + OVERLAY_MOVE_STEP
                bridge.set_position(x, self._overlay_y)
                self._overlay_x = x

        elif hotkey_id == OvHotkeyId.RESIZE_INCREASE:
            with self._overlay_geometry_lock:
                width = self._overlay_width + OVERLAY_RESIZE_WIDTH_STEP
                height = self._overlay_height + OVERLAY_RESIZE_HEIGHT_STEP
                bridge.set_size(width, height)
                self._overlay_width = width
                self._overlay_height = height

        elif hotkey_id == OvHotkeyId.RESIZE_DECREASE:
            with self._overlay_geometry_lock:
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
            alpha = max(
                OVERLAY_MIN_ALPHA,
                self._overlay_alpha - OVERLAY_OPACITY_STEP,
            )
            bridge.set_opacity(alpha)
            self._overlay_alpha = alpha

    def run(self) -> None:
        self._stop_event.clear()

        with OverlayBridge(config=self.overlay_cfg) as bridge:
            bridge.register_hotkey_callback(self._enqueue_hotkey)

            hotkey_failures = register_hotkeys(bridge, self.cfg)

            bridge.set_visible(self._visible)
            if self.llm_client is not None:
                self._transcription_worker = threading.Thread(
                    target=self._run_transcription_worker,
                    args=(bridge,),
                    daemon=True,
                )
                self._transcription_worker.start()
            if self.llm_client is not None:
                self._ocr_worker = threading.Thread(
                    target=self._run_ocr_worker,
                    args=(bridge,),
                    daemon=True,
                )
                self._ocr_worker.start()
            if hotkey_failures:
                warning = "Inicio parcial: algunos atajos no están disponibles:\n" + "\n".join(
                    f"- {failure}" for failure in hotkey_failures
                )
                if any(failure.startswith("Salir:") for failure in hotkey_failures):
                    warning += "\nPara cerrar la aplicación, usá Ctrl+C en la consola."
                bridge.set_status(warning)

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
                # 1. Impedir nuevas operaciones.
                self._stop_event.set()

                with self._audio_lock:
                    self._audio_recording = False

                # 2. Esperar cualquier cierre de audio iniciado por F7.
                self._wait_for_audio_worker()

                # 3. Cerrar audio y Gemini aunque F7 siga activo.
                try:
                    self._stop_live_audio()
                except Exception as exc:
                    print(f"Error durante el cierre de audio: {exc}")

                # 4. Esperar el worker de captura de pantalla.
                self._wait_for_worker()

                # 5. Descartar intervenciones pendientes.
                with self._utterance_lock:
                    while True:
                        try:
                            self._utterance_queue.get_nowait()
                        except queue.Empty:
                            break
                        else:
                            self._utterance_queue.task_done()

                    self._llm_busy.clear()

                # 6. Terminar el worker LLM.
                if self._transcription_worker is not None:
                    self._utterance_queue.put_nowait(None)
                    self._transcription_worker.join(timeout=15)

                    if self._transcription_worker.is_alive():
                        print(
                            "Advertencia: el worker LLM no terminó "
                            "dentro del tiempo esperado."
                        )
                # 7. Descartar capturas OCR pendientes.
                while True:
                    try:
                        self._ocr_queue.get_nowait()
                    except queue.Empty:
                        break
                    else:
                        self._ocr_queue.task_done()

                # 8. Terminar el worker OCR.
                if self._ocr_worker is not None:
                    self._ocr_queue.put_nowait(None)
                    self._ocr_worker.join(timeout=15)

                    if self._ocr_worker.is_alive():
                        print(
                            "Advertencia: el worker OCR no terminó "
                            "dentro del tiempo esperado."
                        )
