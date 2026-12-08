import asyncio
import os
import queue
import threading
import logging
from collections.abc import Callable

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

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
        self._dropped_audio_chunks = 0
        self._audio_queue_lock = threading.Lock()
        self._stopping = False
        self._thread = None
        self._connected = threading.Event()
        self._resume_handle: str | None = None
        self._go_away = threading.Event()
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
        self._resume_handle = None
        self._go_away.clear()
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

                self._dropped_audio_chunks += 1

                if (
                    self._dropped_audio_chunks == 1
                    or self._dropped_audio_chunks % 10 == 0
                ):
                    logger.warning(
                        "Gemini Live: se descartaron %d bloques de audio.",
                        self._dropped_audio_chunks,
                    )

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
        try:
            pending_audio = None

            while not self._stopping:
                self._go_away.clear()

                config = types.LiveConnectConfig(
                    input_audio_transcription=types.AudioTranscriptionConfig(
                        mode=types.AudioTranscriptionConfigMode.VERBATIM
                    ),
                    realtime_input_config=types.RealtimeInputConfig(
                        automatic_activity_detection=types.AutomaticActivityDetection(
                            start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                            end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                            silence_duration_ms=1500,
                        )
                    ),
                    session_resumption=types.SessionResumptionConfig(
                        handle=self._resume_handle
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

                            if self._go_away.is_set() and not self._stopping:
                                if error is not None:
                                    logger.info(
                                        "Gemini Live: receptor finalizado "
                                        "durante el cierre por GoAway."
                                    )
                                return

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
                                while True:
                                    if self._go_away.is_set():
                                        sender_finished = True
                                        break

                                    if pending_audio is not None:
                                        pcm = pending_audio
                                        break

                                    try:
                                        pcm = self._audio_queue.get_nowait()
                                        break
                                    except queue.Empty:
                                        if self._error is not None:
                                            raise RuntimeError(
                                                "Gemini Live receiver failed."
                                            ) from self._error

                                        await asyncio.sleep(0.05)

                                if self._go_away.is_set():
                                    break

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

                                pending_audio = pcm

                                await session.send_realtime_input(
                                    audio=types.Blob(
                                        data=pending_audio,
                                        mime_type="audio/pcm;rate=16000",
                                    )
                                )

                                pending_audio = None

                            if self._go_away.is_set() and not self._stopping:
                                await receiver
                            else:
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

                except Exception as connection_error:
                    if self._go_away.is_set() and not self._stopping:
                        logger.warning(
                            "Gemini Live: conexión cerrada durante GoAway: %s",
                            connection_error,
                        )
                    else:
                        raise

                if self._stopping:
                    break

                if self._go_away.is_set():
                    if not self._resume_handle:
                        raise RuntimeError(
                            "Gemini Live received GoAway without a valid "
                            "session resumption handle."
                        )

                    logger.info(
                        "Gemini Live: reconectando con la sesión anterior."
                    )
                    continue

                break

        except Exception as error:
            logger.exception("Falló la sesión Gemini Live")

            self._error = error
            self._connected.set()

    async def _receive_transcription(self, session) -> None:
        async for message in session.receive():
            resumption_update = message.session_resumption_update

            if resumption_update is not None:
                if resumption_update.resumable and resumption_update.new_handle:
                    self._resume_handle = resumption_update.new_handle
                    logger.info("Gemini Live: identificador de reanudación actualizado.")
                elif not resumption_update.resumable:
                    self._resume_handle = None
                    logger.warning("Gemini Live: la sesión ya no admite reanudación.")
            go_away = message.go_away

            if go_away is not None:
                logger.warning(
                    "Gemini Live: GoAway recibido. Tiempo restante: %s",
                    go_away.time_left,
                )
                self._go_away.set()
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
