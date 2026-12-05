from __future__ import annotations

import time
from typing import TYPE_CHECKING

from orchestrator.bridge import OverlayBridge, OvState
from orchestrator.capture_types import CaptureFrame, OcrResult

if TYPE_CHECKING:
    from orchestrator.pipeline import OverlayPipeline


def run_capture_job(
    pipeline: OverlayPipeline,
    bridge: OverlayBridge,
) -> None:
    w = pipeline.cfg.capture_width
    h = pipeline.cfg.capture_height
    required = w * h * 4

    if len(pipeline._capture_buf) < required:
        pipeline._capture_buf = bytearray(required)

    try:
        if pipeline._stop_event.is_set():
            return

        bridge.set_status(
            f"Capturando región ({pipeline.cfg.capture_x}, "
            f"{pipeline.cfg.capture_y}, {w}x{h})...",
        )

        if pipeline._stop_event.is_set():
            return

        t0 = time.perf_counter()
        written = bridge.capture_region(
            pipeline.cfg.capture_x,
            pipeline.cfg.capture_y,
            w,
            h,
            pipeline._capture_buf,
        )
        capture_ts = time.perf_counter()
        elapsed_ms = (capture_ts - t0) * 1000.0

        if pipeline._stop_event.is_set():
            return

        frame: CaptureFrame | None = None

        if pipeline.ocr_engine is not None:
            frame = CaptureFrame(
                x=pipeline.cfg.capture_x,
                y=pipeline.cfg.capture_y,
                width=w,
                height=h,
                buffer=bytes(
                    memoryview(pipeline._capture_buf)[:written]
                ),
                written=written,
                timestamp=capture_ts,
            )

        if pipeline._stop_event.is_set():
            return

        if pipeline.on_capture is not None:
            pipeline.on_capture(
                pipeline.cfg.capture_x,
                pipeline.cfg.capture_y,
                w,
                h,
                pipeline._capture_buf,
                written,
            )

        if pipeline._stop_event.is_set():
            return

        if pipeline.ocr_engine is not None:
            assert frame is not None
            ocr_result: OcrResult = pipeline.ocr_engine.recognize(frame)

            if pipeline._stop_event.is_set():
                return

            if ocr_result.error:
                bridge.set_status(f"OCR error: {ocr_result.error}")
            elif not ocr_result.text.strip():
                bridge.set_status("OCR: sin texto detectado.")
            else:
                bridge.set_text(ocr_result.text, OvState.IDLE)

            return

        bridge.set_status(
            f"Captura lista: {written} bytes en {elapsed_ms:.1f} ms."
        )

    except Exception as exc:
        if not pipeline._stop_event.is_set():
            try:
                bridge.set_status(f"Error de captura: {exc}")
            except Exception:
                pass
    finally:
        with pipeline._busy_lock:
            pipeline._busy = False
