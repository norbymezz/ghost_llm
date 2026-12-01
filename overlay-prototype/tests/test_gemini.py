from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from orchestrator.llm.gemini import GeminiClient


def main() -> None:
    client = GeminiClient()

    response = client.generate(
        "Respondé exactamente con este texto: GEMINI_OK"
    )

    print("Respuesta de Gemini:")
    print(response)


if __name__ == "__main__":
    main()