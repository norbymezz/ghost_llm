
import asyncio
import time
import wave
from pathlib import Path

from google import genai
from google.genai import types


MODEL = "gemini-3.5-transcribe-live"
AUDIO_FILE = Path("mic_stt_test_16k.wav")
CHUNK_MS = 100
SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_WIDTH = 2
CHUNK_BYTES = SAMPLE_RATE * CHANNELS * SAMPLE_WIDTH * CHUNK_MS // 1000


async def main():
    if not AUDIO_FILE.exists():
        raise FileNotFoundError(AUDIO_FILE)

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

    start_time = time.perf_counter()
    first_text_time = None
    final_text_time = None
    final_received = asyncio.Event()

    async def send_audio(session):
        with wave.open(str(AUDIO_FILE), "rb") as wav:
            if (
                wav.getframerate() != SAMPLE_RATE
                or wav.getnchannels() != CHANNELS
                or wav.getsampwidth() != SAMPLE_WIDTH
            ):
                raise ValueError("El WAV debe ser PCM mono, 16 kHz y 16 bits")

            while True:
                chunk = wav.readframes(CHUNK_BYTES // SAMPLE_WIDTH)
                if not chunk:
                    break

                await session.send_realtime_input(
                    audio=types.Blob(
                        data=chunk,
                        mime_type="audio/pcm;rate=16000",
                    )
                )
                await asyncio.sleep(CHUNK_MS / 1000)

        await session.send_realtime_input(audio_stream_end=True)
        print("\n[Audio enviado completamente]")

    async def receive_transcription(session):
        nonlocal first_text_time, final_text_time

        async for message in session.receive():
            content = message.server_content
            if content is None:
                continue

            interim = content.interim_input_transcription
            final = content.input_transcription

            if interim and interim.text:
                if first_text_time is None:
                    first_text_time = time.perf_counter()
                    print(
                        f"\n[Primer texto: "
                        f"{first_text_time - start_time:.3f} s]"
                    )
                print(f"\r[PARCIAL] {interim.text}", end="", flush=True)

            if final and final.text:
                final_text_time = time.perf_counter()
                print(f"\n[FINAL] {final.text}")
                final_received.set()
                break

    async with client.aio.live.connect(
        model=MODEL,
        config=config,
    ) as session:
        print(f"Modelo: {MODEL}")
        print(f"Audio: {AUDIO_FILE}")
        print(f"Bloques: {CHUNK_MS} ms")
        print("Iniciando...\n")

        sender = asyncio.create_task(send_audio(session))
        receiver = asyncio.create_task(receive_transcription(session))

        await sender

        try:
            await asyncio.wait_for(final_received.wait(), timeout=5)
        except asyncio.TimeoutError:
            print("\n[No llegó la transcripción final en 5 segundos]")

        if not receiver.done():
            receiver.cancel()
            await asyncio.gather(receiver, return_exceptions=True)

    elapsed = time.perf_counter() - start_time

    print(f"\nTiempo total: {elapsed:.3f} s")

    if first_text_time is not None:
        print(f"Tiempo hasta primer texto: {first_text_time - start_time:.3f} s")

    if final_text_time is not None:
        print(f"Tiempo hasta texto final: {final_text_time - start_time:.3f} s")
    else:
        print("No se recibió texto final.")


if __name__ == "__main__":
    asyncio.run(main())
