from __future__ import annotations

from orchestrator.bridge import OverlayBridge, OvState


def run_ocr_worker(
    pipeline,
    bridge: OverlayBridge,
) -> None:
    while True:
        prompt = pipeline._ocr_queue.get()

        try:
            if prompt is None:
                break

            if pipeline._stop_event.is_set():
                continue

            with pipeline._response_lock:
                try:
                    chunks: list[str] = []

                    for fragment in pipeline.llm_client.generate_stream(
                        prompt,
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
                    print(f"Error procesando captura OCR: {exc}")

                    if not pipeline._stop_event.is_set():
                        try:
                            bridge.set_status(f"Error LLM: {exc}")
                        except Exception:
                            pass

        finally:
            pipeline._ocr_queue.task_done()
