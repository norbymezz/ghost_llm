import asyncio
import os
import queue
import threading
import traceback
from collections.abc import Callable

from google import genai
from google.genai import types


class GeminiLiveSpeechToTextClient:
    """Persistent streaming speech-to-text client using Gemini Live."""

    def __init__(
        self,
        model: str = "gemini-3.5-transcribe-live",
        api_key: str | None = None,
    ):
        api_key = api_key or os.getenv("GEMINI_API_KEY")

        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")

        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(api_version="v1beta"),
        )
        self._model = model
        self._audio_queue = queue.Queue(maxsize=5)
        self._audio_queue_lock = threading.Lock()
        self._stopping = False
        self._thread = None
        self._connected = threading.Event()
        self._error = None
        self._on_partial = None
        self._on_final = None

    def _signal_stop(self) -> None:
        with self._audio_queue_lock:
            if self._stopping:
                return

            self._stopping = True

            while True:
                try:
                    self._audio_queue.get_nowait()
                except queue.Empty:
                    break

            self._audio_queue.put_nowait(None)

    def start(
        self,
        on_partial: Callable[[str], None] | None = None,
        on_final: Callable[[str], None] | None = None,
    ) -> None:
        if self._thread is not None and self._thread.is_alive():
            raise RuntimeError("Gemini Live session is already running.")

        with self._audio_queue_lock:
            self._audio_queue = queue.Queue(maxsize=5)
            self._stopping = False
        self._connected.clear()
        self._error = None
        self._on_partial = on_partial
        self._on_final = on_final

        self._thread = threading.Thread(
            target=lambda: asyncio.run(self._run()),
            daemon=True,
        )
        self._thread.start()

        if not self._connected.wait(timeout=20):
            self._signal_stop()
            self._thread.join(timeout=5)
            raise RuntimeError("Gemini Live connection timed out.")

        if self._error is not None:
            self._thread.join(timeout=5)
            raise RuntimeError("Gemini Live connection failed.") from self._error

    def send_audio(self, pcm: bytes) -> None:
        if not pcm:
            return

        if self._error is not None:
            raise RuntimeError("Gemini Live session failed.") from self._error

        if self._thread is None or not self._thread.is_alive():
            raise RuntimeError("Gemini Live session is not running.")

        with self._audio_queue_lock:
            if self._stopping:
                return

            try:
                self._audio_queue.put_nowait(pcm)
            except queue.Full:
                try:
                    self._audio_queue.get_nowait()
                except queue.Empty:
                    pass

                self._audio_queue.put_nowait(pcm)

    def stop(self) -> None:
        thread = self._thread
        if thread is None:
            return

        self._signal_stop()
        thread.join(timeout=10)

        if thread.is_alive():
            raise RuntimeError("Gemini Live session did not stop in time.")

        if self._thread is thread:
            self._thread = None

        if self._error is not None:
            raise RuntimeError("Gemini Live transcription failed.") from self._error

    async def _run(self) -> None:
        config = types.LiveConnectConfig(
            input_audio_transcription=types.AudioTranscriptionConfig(
                mode=types.AudioTranscriptionConfigMode.VERBATIM
            ),
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                    silence_duration_ms=1200,
                )
            ),
        )

        try:
            async with self._client.aio.live.connect(
                model=self._model,
                config=config,
            ) as session:
                self._connected.set()

                sender_finished = False

                def report_receiver_result(task):
                    if task.cancelled():
                        return

                    error = task.exception()

                    if error is None and sender_finished:
                        return

                    if error is None:
                        error = RuntimeError(
                            "Gemini Live transcription stream ended unexpectedly."
                        )

                    self._error = error
                    self._signal_stop()

                receiver = asyncio.create_task(
                    self._receive_transcription(session)
                )
                receiver.add_done_callback(report_receiver_result)

                try:
                    while True:
                        pcm = await asyncio.to_thread(
                            self._audio_queue.get
                        )

                        if self._error is not None:
                            raise RuntimeError(
                                "Gemini Live receiver failed."
                            ) from self._error

                        if pcm is None:
                            sender_finished = True
                            await session.send_realtime_input(
                                audio_stream_end=True
                            )
                            break

                        await session.send_realtime_input(
                            audio=types.Blob(
                                data=pcm,
                                mime_type="audio/pcm;rate=16000",
                            )
                        )

                    try:
                        await asyncio.wait_for(receiver, timeout=5)
                    except asyncio.TimeoutError:
                        receiver.cancel()
                        await asyncio.gather(
                            receiver,
                            return_exceptions=True,
                        )

                finally:
                    if not receiver.done():
                        receiver.cancel()
                        await asyncio.gather(
                            receiver,
                            return_exceptions=True,
                        )

        except Exception as error:
            print("[GEMINI ERROR] Falló la sesión Live")
            print(f"[GEMINI ERROR] Tipo: {type(error).__name__}")
            print(f"[GEMINI ERROR] Detalle: {error}")
            traceback.print_exc()

            self._error = error
            self._connected.set()

    async def _receive_transcription(self, session) -> None:
        async for message in session.receive():
            print("[GEMINI RECEIVE] llegó un mensaje")
            content = message.server_content

            if content is None:
                continue

            interim = content.interim_input_transcription
            final = content.input_transcription

            if interim and interim.text and self._on_partial is not None:
                self._on_partial(interim.text)

            if final and final.text:
                if self._on_final is not None:
                    self._on_final(final.text)

                if self._on_partial is not None:
                    self._on_partial("")
