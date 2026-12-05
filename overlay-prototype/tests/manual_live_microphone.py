
import asyncio
import time

import numpy as np
import soundcard as sc
from scipy.signal import resample_poly

from google import genai
from google.genai import types


MODEL = "gemini-3.5-transcribe-live"

CAPTURE_RATE = 44100
TARGET_RATE = 16000
BLOCK_MS = 100
BLOCK_FRAMES = CAPTURE_RATE * BLOCK_MS // 1000


async def main():
    microphone = sc.default_microphone()

    if microphone is None:
        raise RuntimeError("No se encontró un micrófono.")

    print(f"Micrófono: {microphone.name}")
    print("Conectando con Gemini Live...")

    client = genai.Client(
        http_options=types.HttpOptions(api_version="v1beta")
    )

    config = types.LiveConnectConfig(
        input_audio_transcription=types.AudioTranscriptionConfig(
            mode=types.AudioTranscriptionConfigMode.VERBATIM
        ),
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(
                start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                silence_duration_ms=800,
            )
        ),
    )

    final_received = asyncio.Event()
    final_texts = []
    start_time = time.perf_counter()
    timings = {
        "connected": None,
        "capture_started": None,
        "first_partial": None,
        "final": None,
    }

    async def receive_transcription(session):
        async for message in session.receive():
            content = message.server_content

            if content is None:
                continue

            interim = content.interim_input_transcription
            final = content.input_transcription

            if interim and interim.text:
                if timings["first_partial"] is None:
                    timings["first_partial"] = time.perf_counter()

                print(f"\r[PARCIAL] {interim.text}", end="", flush=True)

            if final and final.text:
                timings["final"] = time.perf_counter()
                final_texts.append(final.text)
                print(f"\n[FINAL] {final.text}", flush=True)
                final_received.set()

    async with client.aio.live.connect(
        model=MODEL,
        config=config,
    ) as session:

        timings["connected"] = time.perf_counter()
        receiver = asyncio.create_task(
            receive_transcription(session)
        )

        print("\nHablá cuando quieras.")
        print("Presioná Enter para terminar.\n")

        try:
            with microphone.recorder(
                samplerate=CAPTURE_RATE,
                blocksize=BLOCK_FRAMES,
            ) as recorder:

                timings["capture_started"] = time.perf_counter()
                stop_task = asyncio.create_task(
                    asyncio.to_thread(input, "Grabando... ")
                )

                while not stop_task.done():
                    audio = await asyncio.to_thread(
                        recorder.record,
                        numframes=BLOCK_FRAMES,
                    )

                    if len(audio) == 0:
                        continue

                    # Estéreo -> mono
                    mono = audio.mean(axis=1)

                    # 44.1 kHz -> 16 kHz
                    resampled = resample_poly(
                        mono,
                        TARGET_RATE,
                        CAPTURE_RATE,
                    )

                    # float32 -> PCM int16
                    pcm = (
                        np.clip(resampled, -1.0, 1.0) * 32767
                    ).astype(np.int16)

                    await session.send_realtime_input(
                        audio=types.Blob(
                            data=pcm.tobytes(),
                            mime_type="audio/pcm;rate=16000",
                        )
                    )

                await stop_task

        finally:
            print("\nCerrando flujo de audio...")

            await session.send_realtime_input(
                audio_stream_end=True
            )

            if not final_received.is_set():
                try:
                    await asyncio.wait_for(
                        final_received.wait(),
                        timeout=5,
                    )
                except asyncio.TimeoutError:
                    print("No llegó la transcripción final.")

            receiver.cancel()
            await asyncio.gather(
                receiver,
                return_exceptions=True,
            )

    print("\n--- Resultado ---")
    print(" ".join(final_texts) if final_texts else "Sin transcripción final.")
    print("\n--- Latencias ---")

    connected = timings["connected"]
    capture = timings["capture_started"]
    partial = timings["first_partial"]
    final = timings["final"]

    print(f"Conexión: {connected - start_time:.2f} s")
    print(f"Inicio de captura: {capture - connected:.2f} s después de conectar")

    if partial is not None:
        print(f"Primer parcial: {partial - capture:.2f} s desde captura")
    else:
        print("Primer parcial: no recibido")

    if final is not None:
        print(f"Texto final: {final - capture:.2f} s desde captura")
    else:
        print("Texto final: no recibido")

    print(f"Tiempo total: {time.perf_counter() - start_time:.2f} s")


if __name__ == "__main__":
    asyncio.run(main())
