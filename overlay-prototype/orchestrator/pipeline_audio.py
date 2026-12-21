from __future__ import annotations

import queue
import threading
import logging
import webrtcvad
import time
from uuid import uuid4

from orchestrator.bridge import OverlayBridge, OvState
from orchestrator.operation_mode import ModeAction, OperationMode
from orchestrator.operation_intent_resolver import (
    IntentType,
    OperationIntentResolver,
)
from orchestrator.interaction_trace import (
    reset_interaction_id,
    set_interaction_id,
)

logger = logging.getLogger(__name__)

def _trace_vad(pipeline, event: str, **details) -> None:
    timer_active = pipeline._vad_flush_timer is not None

    print(
        f"[VAD-TRACE] t={time.monotonic():.3f} "
        f"thread={threading.current_thread().name} "
        f"event={event} "
        f"silence_ms={pipeline._vad_silence_ms} "
        f"speech_seen={pipeline._vad_speech_seen} "
        f"timer_active={timer_active} "
        f"pending_parts={len(pipeline._pending_transcript_parts)} "
        f"details={details!r}",
        flush=True,
    )

def _schedule_transcription_flush_locked(pipeline) -> None:
    """Programa el envío y asigna una identidad al temporizador."""
    if pipeline._vad_flush_timer is not None:
        pipeline._vad_flush_timer.cancel()

    token = object()
    pipeline._vad_flush_token = token

    delay = pipeline.cfg.transcription_grace_ms / 1000

    timer = threading.Timer(
        delay,
        _flush_pending_transcription,
        args=(pipeline, token),
    )
    timer.daemon = True
    pipeline._vad_flush_timer = timer
    timer.start()
    _trace_vad(
        pipeline,
        "FLUSH_SCHEDULED",
        delay_ms=pipeline.cfg.transcription_grace_ms,
        token=id(token),
    )


def _flush_pending_transcription(pipeline, token=None) -> None:
    """Encola una intervención si el temporizador sigue vigente."""
    with pipeline._utterance_lock:
        _trace_vad(
            pipeline,
            "FLUSH_CALLBACK",
            token=id(token) if token is not None else None,
            token_valid=(
                token is None or token is pipeline._vad_flush_token
            ),
        )
        if token is not None and token is not pipeline._vad_flush_token:
            return

        pipeline._vad_flush_token = None

        if pipeline._vad_flush_timer is not None:
            pipeline._vad_flush_timer.cancel()
            pipeline._vad_flush_timer = None

        if pipeline._stop_event.is_set():
            return

        if not pipeline._pending_transcript_parts:
            return

        text = " ".join(pipeline._pending_transcript_parts).strip()

        if not text:
            pipeline._pending_transcript_parts.clear()
            return

        try:
            pipeline._utterance_queue.put_nowait(text)
            _trace_vad(
                pipeline,
                "FLUSH_ENQUEUED",
                chars=len(text),
                text=text,
            )
            pipeline._pending_transcript_parts.clear()
            pipeline._llm_busy.set()

            pipeline._vad_speech_seen = False
            pipeline._vad_silence_ms = 0

            print(f"[STT] Intervención completa: {text}")

        except queue.Full:
            print("[STT] Cola llena. Se reintentará el envío.")
            _schedule_transcription_flush_locked(pipeline)

def _process_vad_audio(pipeline, pcm: bytes) -> None:
    """Analiza PCM mono, int16, 16 kHz en fragmentos de 10 ms."""
    frame_bytes = 320  # 160 muestras × 2 bytes
    frame_duration_ms = 10

    with pipeline._utterance_lock:
        pipeline._vad_pcm_buffer.extend(pcm)

        while len(pipeline._vad_pcm_buffer) >= frame_bytes:
            frame = bytes(pipeline._vad_pcm_buffer[:frame_bytes])
            del pipeline._vad_pcm_buffer[:frame_bytes]

            speech = pipeline._vad.is_speech(frame, 16000)

            if speech:
                pipeline._vad_speech_seen = True
                pipeline._vad_silence_ms = 0

                if pipeline._vad_flush_timer is not None:
                    _trace_vad(pipeline, "FLUSH_CANCELLED_BY_SPEECH")
                    pipeline._vad_flush_timer.cancel()
                    pipeline._vad_flush_timer = None
                    pipeline._vad_flush_token = None

                continue

            if not pipeline._vad_speech_seen:
                continue

            pipeline._vad_silence_ms += frame_duration_ms

            if (
                pipeline._vad_silence_ms
                >= pipeline.cfg.vad_silence_duration_ms
                and pipeline._vad_flush_timer is None
            ):
                _trace_vad(pipeline, "VAD_SILENCE_THRESHOLD_REACHED")
                print(
                    "[VAD] Silencio detectado: "
                    f"{pipeline._vad_silence_ms} ms"
                )
                _schedule_transcription_flush_locked(pipeline)


def on_partial_transcription(
    pipeline,
    bridge: OverlayBridge,
    text: str,
) -> None:
    if pipeline._stop_event.is_set():
        return

    if not pipeline._response_lock.acquire(blocking=False):
        return

    try:
        with pipeline._utterance_lock:
            if pipeline._stop_event.is_set() or pipeline._llm_busy.is_set():
                return

            visible_parts = [
                *pipeline._pending_transcript_parts,
                text.strip(),
            ]
            accumulated = " ".join(
                part for part in visible_parts if part
            ).strip()

            if not accumulated:
                return

            try:
                bridge.set_text(accumulated, OvState.STREAMING)
            except Exception as exc:
                print(f"Error mostrando transcripción parcial: {exc}")

    finally:
        pipeline._response_lock.release()


def on_final_transcription(pipeline, text: str) -> None:
    if pipeline._stop_event.is_set():
        return

    text = text.strip()
    if not text:
        return

    logger.info("STT final recibido (%d caracteres): %r", len(text), text)

    with pipeline._utterance_lock:
        if pipeline._stop_event.is_set():
            return

        pipeline._pending_transcript_parts.append(text)
        _trace_vad(
            pipeline,
            "GEMINI_FINAL_RECEIVED",
            chars=len(text),
            text=text,
        )
        print(f"[STT] Fragmento final acumulado: {text}")

        if (
            pipeline._vad_silence_ms
            >= pipeline.cfg.vad_silence_duration_ms
            and pipeline._vad_flush_timer is None
        ):
            _schedule_transcription_flush_locked(pipeline)

def _refresh_operational_state(controller):
    """Refresh the current request and pending consents."""
    state = controller.current_state()

    if state is not None:
        if state.status == "executing":
            controller.refresh_execution()
        else:
            controller.refresh()

    if controller.session_id is not None:
        controller.get_consents()

    return controller.current_state()

def _format_interaction_state(state) -> str:
    lines = []

    if state is not None:
        lines.append(f"Estado: {state.status}")

        if state.question:
            lines.append(state.question)

        if state.missing_parameters:
            lines.append(
                "Parámetros pendientes: "
                + ", ".join(state.missing_parameters)
            )

        if state.requires_approval:
            plan = state.plan or {}

            descriptions = {
                item["operation"]: item
                for item in state.plan_descriptions
            }

            for operation in plan.get("operations", []):
                operation_name = operation.get("operation")
                info = descriptions.get(operation_name, {})

                lines.append(
                    info.get("description") or str(operation_name or "")
                )

                parameter_descriptions = {
                    parameter["name"]: parameter
                    for parameter in info.get("parameters", [])
                }

                for name, value in operation.get("parameters", {}).items():
                    parameter = parameter_descriptions.get(name, {})
                    detail = parameter.get("description")

                    line = f"{name} = {value}"

                    if detail:
                        line += f" — {detail}"

                    lines.append(line)

            lines.append("El plan requiere aprobación.")

        if state.requires_consent:
            lines.append(
                f"Consentimientos pendientes: "
                f"{len(state.pending_consents)}"
            )

        if state.terminal:
            lines.append("La solicitud alcanzó un estado terminal.")

    return "\n".join(lines) or "No hay una solicitud activa."

def run_transcription_worker(
    pipeline,
    bridge: OverlayBridge,
) -> None:
    resolver = OperationIntentResolver()

    while True:
        transcription = pipeline._utterance_queue.get()
        trace_token = None

        try:
            if transcription is None:
                break

            if pipeline._stop_event.is_set():
                continue

            interaction_id = uuid4().hex[:12]
            trace_token = set_interaction_id(interaction_id)
            logger.info(
                "[COORDINATION] INTERVENTION_RECEIVED interaction_id=%s text=%r",
                interaction_id,
                transcription,
            )

            with pipeline._response_lock:
                detector = pipeline.operation_mode_detector
                controller = pipeline.interaction_controller

                try:
                    action = detector.detect_final_utterance(
                        transcription
                    )

                    if action is ModeAction.ACTIVATED:
                        if controller is None:
                            bridge.set_status(
                                "Modo operativo no disponible: "
                                "controlador no configurado."
                            )
                            continue

                        try:
                            controller.start_session()
                            detector.confirm_activation()

                            bridge.set_status("Modo operativo activado.")
                            bridge.set_text(
                                "Estoy escuchando solicitudes de operaciones.",
                                OvState.RESPONSE,
                            )

                        except Exception as exc:
                            logger.exception(
                                "No se pudo activar el modo operativo"
                            )
                            bridge.set_status(
                                f"No se pudo activar el modo operativo: {exc}"
                            )

                        continue

                    if action is ModeAction.DEACTIVATED:
                        detector.confirm_deactivation()

                        bridge.set_status(
                            "Modo operativo desactivado. "
                            "Volviendo a conversación."
                        )
                        bridge.set_text(
                            "Modo conversación.",
                            OvState.RESPONSE,
                        )
                        continue

                    if detector.mode is OperationMode.OPERATIONAL:
                        if controller is None:
                            bridge.set_status(
                                "Modo operativo sin controlador disponible."
                            )
                            continue

                        state = _refresh_operational_state(controller)
                        logger.info(
                            "[COORDINATION] STATE_BEFORE_INTENT interaction_id=%s request_id=%s status=%s",
                            interaction_id,
                            state.request_id if state else None,
                            state.status if state else None,
                        )
                        intent = resolver.resolve(transcription, state)
                        logger.info(
                            "[COORDINATION] INTENT_RESOLVED interaction_id=%s intent_type=%s text=%r",
                            interaction_id,
                            intent.type.value,
                            intent.text,
                        )

                        if intent.type is IntentType.NONE:
                            logger.info(
                                "[COORDINATION] INTENT_IGNORED interaction_id=%s reason=%r",
                                interaction_id,
                                intent.reason,
                            )
                            bridge.set_text(
                                intent.reason or "No se reconoció una acción válida.",
                                OvState.RESPONSE,
                            )
                            continue

                        if intent.type is IntentType.NEW_REQUEST:
                            state = controller.submit(intent.text)

                        elif intent.type is IntentType.RESPOND_TO_REQUEST:
                            state = controller.respond_to_request(intent.text)

                        elif intent.type is IntentType.APPROVE_PLAN:
                            controller.approve_request()
                            bridge.set_text(
                                "Plan aprobado. Esperando la orden de ejecución.",
                                OvState.RESPONSE,
                            )
                            continue

                        elif intent.type is IntentType.APPROVE_AND_START:
                            controller.approve_and_start()
                            state = controller.current_state()

                        elif intent.type is IntentType.START_EXECUTION:
                            controller.start_execution()
                            state = controller.current_state()

                        elif intent.type is IntentType.APPROVE_CONSENT:
                            controller.respond_to_consent(
                                intent.consent_request_id,
                                "approved",
                            )
                            state = controller.current_state()

                        elif intent.type is IntentType.DENY_CONSENT:
                            controller.respond_to_consent(
                                intent.consent_request_id,
                                "denied",
                            )
                            state = controller.current_state()

                        elif intent.type is IntentType.REFRESH_STATUS:
                            state = controller.current_state()

                            if state is not None:
                                if state.status == "executing":
                                    state = controller.refresh_execution()
                                else:
                                    state = controller.refresh()

                        elif intent.type is IntentType.REJECT_PLAN:
                            state = controller.reject_request()

                        elif intent.type is IntentType.CANCEL_EXECUTION:
                            controller.cancel_execution()
                            bridge.set_text(
                                "Solicitud de cancelación enviada.",
                                OvState.RESPONSE,
                            )
                            continue

                        logger.info(
                            "[COORDINATION] INTERACTION_STATE interaction_id=%s request_id=%s status=%s missing_parameters=%r error_code=%s",
                            interaction_id,
                            getattr(state, "request_id", None),
                            getattr(state, "status", None),
                            getattr(state, "missing_parameters", ()),
                            getattr(state, "error_code", None),
                        )
                        bridge.set_text(
                            _format_interaction_state(state),
                            OvState.RESPONSE,
                        )
                        continue

                    # Modo conversación: conservar Gemini actual.
                    chunks: list[str] = []

                    for fragment in pipeline.llm_client.generate_stream(
                        transcription,
                        system_context=pipeline.cfg.system_context,
                    ):
                        if pipeline._stop_event.is_set():
                            break

                        if not fragment:
                            continue

                        chunks.append(fragment)
                        bridge.set_text(
                            "".join(chunks),
                            OvState.RESPONSE,
                        )

                    if not pipeline._stop_event.is_set():
                        response = "".join(chunks).strip()
                        bridge.set_text(
                            response or "El modelo no devolvió texto.",
                            OvState.RESPONSE,
                        )

                except Exception as exc:
                    logger.exception("Error procesando intervención")

                    if not pipeline._stop_event.is_set():
                        if detector.mode is OperationMode.CONVERSATION:
                            bridge.set_status(f"Error LLM: {exc}")
                        else:
                            bridge.set_status(
                                f"Error de coordinación: {exc}"
                            )

                finally:
                    with pipeline._utterance_lock:
                        if pipeline._utterance_queue.empty():
                            pipeline._llm_busy.clear()

        finally:
            if trace_token is not None:
                reset_interaction_id(trace_token)
            pipeline._utterance_queue.task_done()

def stop_live_audio(pipeline) -> None:
    errors = []

    try:
        if pipeline.audio_capture is not None:
            pipeline.audio_capture.stop()
    except Exception as exc:
        errors.append(exc)

    try:
        if pipeline.stt_client is not None:
            pipeline.stt_client.stop()
    except Exception as exc:
        errors.append(exc)

    _flush_pending_transcription(pipeline)

    if errors:
        raise RuntimeError(
            "Errores al detener la sesión: "
            + "; ".join(str(error) for error in errors)
        ) from errors[0]


def run_audio_stop_job(
    pipeline,
    bridge: OverlayBridge,
) -> None:
    try:
        stop_live_audio(pipeline)

        if not pipeline._stop_event.is_set():
            bridge.set_status("Escucha detenida.")

    except Exception as exc:
        print(f"Error al detener la sesión de audio: {exc}")

        if not pipeline._stop_event.is_set():
            try:
                bridge.set_status(f"Error al detener el audio: {exc}")
            except Exception:
                pass

    finally:
        with pipeline._audio_lock:
            pipeline._audio_worker = None


def start_live_audio(pipeline, bridge: OverlayBridge) -> None:
    print("[AUDIO] Iniciando Gemini por hotkey")
    with pipeline._utterance_lock:
        if pipeline._vad_flush_timer is not None:
            pipeline._vad_flush_timer.cancel()

        pipeline._vad_flush_timer = None
        pipeline._vad_flush_token = None
        pipeline._pending_transcript_parts.clear()

        pipeline._vad = webrtcvad.Vad(pipeline.cfg.vad_aggressiveness)
        pipeline._vad_pcm_buffer.clear()
        pipeline._vad_silence_ms = 0
        pipeline._vad_speech_seen = False
    pipeline.stt_client.start(
        on_partial=lambda text: on_partial_transcription(
            pipeline, bridge, text
        ),
        on_final=lambda text: on_final_transcription(pipeline, text),
    )

    audio_chunks_seen = 0

    def send_audio_to_gemini(pcm: bytes) -> None:
        nonlocal audio_chunks_seen
        audio_chunks_seen += 1

        if audio_chunks_seen <= 5:
            print(
                f"[AUDIO -> GEMINI] "
                f"Bloque {audio_chunks_seen}: {len(pcm)} bytes"
            )

        _process_vad_audio(pipeline, pcm)
        pipeline.stt_client.send_audio(pcm)

    pipeline.audio_capture.start(send_audio_to_gemini)
    pipeline._audio_recording = True
    source_label = (
        "audio remoto"
        if pipeline.cfg.audio_source == "system"
        else "micrófono"
    )
    bridge.set_status(f"Escuchando {source_label}...")


def start_audio_stop_worker(pipeline, bridge: OverlayBridge) -> None:
    worker = threading.Thread(
        target=run_audio_stop_job,
        args=(pipeline, bridge),
        daemon=True,
    )
    pipeline._audio_worker = worker

    try:
        worker.start()
    except RuntimeError as exc:
        pipeline._audio_worker = None
        bridge.set_status(f"No se pudo detener el audio: {exc}")


def handle_audio_hotkey(pipeline, bridge: OverlayBridge) -> None:
    if (
        pipeline.audio_capture is None
        or pipeline.stt_client is None
        or pipeline.llm_client is None
    ):
        bridge.set_status("Audio no configurado.")
        return

    with pipeline._audio_lock:
        if pipeline._audio_recording:
            pipeline._audio_recording = False
            start_audio_stop_worker(pipeline, bridge)
            return

        if (
            pipeline._audio_worker is not None
            and pipeline._audio_worker.is_alive()
        ):
            bridge.set_status(
                "Esperando a que finalice la operación de audio..."
            )
            return

        if (
            pipeline._transcription_worker is None
            or not pipeline._transcription_worker.is_alive()
        ):
            bridge.set_status(
                "El procesador de transcripciones no está disponible."
            )
            return

        try:
            start_live_audio(pipeline, bridge)

        except Exception as exc:
            try:
                pipeline.audio_capture.stop()
            except Exception:
                pass

            try:
                pipeline.stt_client.stop()
            except Exception:
                pass

            pipeline._audio_recording = False
            bridge.set_status(f"No se pudo iniciar la escucha: {exc}")
