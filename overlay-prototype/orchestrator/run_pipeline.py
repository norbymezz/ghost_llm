from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from orchestrator.bridge import OverlayConfig
from orchestrator.pipeline import OverlayPipeline, PipelineConfig
from orchestrator.debug_capture import make_png_capture_handler
from orchestrator.tesseract_ocr import TesseractOcrEngine
from orchestrator.audio import MicrophoneCapture, SystemAudioCapture
from orchestrator.stt import GeminiLiveSpeechToTextClient
from orchestrator.llm.gemini import GeminiClient
from orchestrator.config_window import show_config_window
from orchestrator.session_context import build_system_context
from orchestrator.session_storage import DEBUG_CAPTURES_DIR
from orchestrator.logging_config import setup_logging
from orchestrator.coordination_client import CoordinationClient
from orchestrator.interaction_controller import InteractionController

def main() -> None:
    log_file = setup_logging()
    print(f"Log persistente: {log_file}")
    options = show_config_window()

    if options is None:
        print("Inicio cancelado por el usuario.")
        return

    system_context = build_system_context(options)
    overlay_cfg = OverlayConfig(
        x=80,
        y=80,
        width=540,
        height=240,
        exclude_from_capture=True,
        topmost=True,
        click_through=options.click_through,
    )
    pipeline_cfg = PipelineConfig(
        capture_x=0,
        capture_y=0,
        capture_width=640,
        capture_height=360,
        system_context=system_context,
        audio_source=options.audio_source,
    )
    ocr_engine = TesseractOcrEngine(
        lang="eng",
        psm=6,
        timeout_s=5.0,
    )
    audio_capture = SystemAudioCapture() if options.audio_source == "system" else MicrophoneCapture()
    stt_client = GeminiLiveSpeechToTextClient(api_key=options.api_key)
    llm_client = GeminiClient(api_key=options.api_key)
    coordination_client = CoordinationClient(
        base_url=options.coordination_base_url,
        token=options.coordination_token,
    )
    interaction_controller = InteractionController(
        coordination_client
    )
    pipeline = OverlayPipeline(
        overlay_cfg=overlay_cfg,
        pipeline_cfg=pipeline_cfg,
        on_capture=make_png_capture_handler(
            output_dir=DEBUG_CAPTURES_DIR,
            enabled=True,
        ),
        ocr_engine=ocr_engine,
        audio_capture=audio_capture,
        stt_client=stt_client,
        llm_client=llm_client,
        interaction_controller=interaction_controller,
    )
    pipeline.run()


if __name__ == "__main__":
    main()
