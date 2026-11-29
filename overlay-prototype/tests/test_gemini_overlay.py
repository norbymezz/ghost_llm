from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from orchestrator.bridge import OverlayBridge, OvState
from orchestrator.llm.gemini import GeminiClient


def main() -> None:
    llm = GeminiClient()

    with OverlayBridge() as overlay:
        overlay.set_visible(True)
        overlay.set_text("Consultando Gemini...", OvState.THINKING)

        response = llm.generate(
            "Explicá en español, en no más de tres líneas, "
            "qué es un modelo de lenguaje."
        )

        overlay.set_text(response, OvState.STREAMING)

        time.sleep(10)


if __name__ == "__main__":
    main()
