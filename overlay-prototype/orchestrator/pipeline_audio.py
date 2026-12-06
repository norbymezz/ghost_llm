from __future__ import annotations

import queue
import threading

from orchestrator.bridge import OverlayBridge, OvState


def on_partial_transcription(
    pipeline,
    bridge: OverlayBridge,
    text: str,
) -> None:
    if pipeline._stop_event.is_set() or not text:
        return

    with pipeline._utterance_lock:
        if pipeline._stop_event.is_set() or pipeline._llm_busy.is_set():
            return

        try:
            bridge.set_text(text, OvState.STREAMING)
        except Exception as exc:
            print(f"Error mostrando transcripción parcial: {exc}")


def on_final_transcription(pipeline, text: str) -> None:
    if pipeline._stop_event.is_set():
        return

    text = text.strip()

    if not text:
        return

    with pipeline._utterance_lock:
        if pipeline._stop_event.is_set():
            return

        try:
            pipeline._utterance_queue.put_nowait(text)
            pipeline._llm_busy.set()
            print(f"[STT] Intervención recibida: {text}")
        except queue.Full:
            print("[STT] Cola llena. Se descartó una intervención.")


def run_transcription_worker(
    pipeline,
    bridge: OverlayBridge,
) -> None:
    while True:
        transcription = pipeline._utterance_queue.get()

        try:
            if transcription is None:
                break

            if pipeline._stop_event.is_set():
                continue

            try:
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
                print(f"Error procesando intervención: {exc}")

                if not pipeline._stop_event.is_set():
                    try:
                        bridge.set_status(f"Error LLM: {exc}")
                    except Exception:
                        pass

            finally:
                with pipeline._utterance_lock:
                    if pipeline._utterance_queue.empty():
                        pipeline._llm_busy.clear()

        finally:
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
