from __future__ import annotations

import sys
from pathlib import Path
import time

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
                    # Medición tradicional: generate()
                    overlay.set_text("Consultando Gemini (respuesta completa)...", OvState.THINKING)

                    start = time.perf_counter()
                    response = llm.generate(prompt)
                    generate_time = time.perf_counter() - start

                    overlay.set_text(response, OvState.IDLE)

                    print("\n--- generate() ---")
                    print(response)
                    print(f"Tiempo total: {generate_time:.2f} s")


                    # Medición incremental: generate_stream()
                    overlay.set_text("Consultando Gemini (streaming)...", OvState.THINKING)

                    chunks = []
                    start = time.perf_counter()
                    first_chunk_time = None

                    for fragment in llm.generate_stream(prompt):
                        if first_chunk_time is None:
                            first_chunk_time = time.perf_counter() - start

                        chunks.append(fragment)
                        partial_response = "".join(chunks)

                        overlay.set_text(partial_response, OvState.STREAMING)
                        print(fragment, end="", flush=True)

                    stream_time = time.perf_counter() - start
                    stream_response = "".join(chunks)

                    overlay.set_text(stream_response, OvState.IDLE)

                    print("\n\n--- generate_stream() ---")
                    print(f"Primer fragmento: {first_chunk_time:.2f} s")
                    print(f"Tiempo total: {stream_time:.2f} s")

                except Exception as error:
                    message = f"Error al consultar Gemini: {error}"
                    overlay.set_text(message, OvState.ERROR)
                    print(message)

            except (KeyboardInterrupt, EOFError):
                break


if __name__ == "__main__":
    main()
