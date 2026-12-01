from __future__ import annotations

import sys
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
        overlay.set_text("Esperando un prompt...", OvState.IDLE)

        while True:
            try:
                prompt = input("\nPrompt (o /salir): ").strip()

                if prompt.lower() == "/salir":
                    break

                if not prompt:
                    continue

                overlay.set_text("Consultando Gemini...", OvState.THINKING)

                try:
                    response = llm.generate(prompt)
                    overlay.set_text(response, OvState.STREAMING)
                    print("\nRespuesta:\n", response)

                except Exception as error:
                    message = f"Error al consultar Gemini: {error}"
                    overlay.set_text(message, OvState.ERROR)
                    print(message)

            except (KeyboardInterrupt, EOFError):
                break


if __name__ == "__main__":
    main()
