import io
import threading
import wave

import numpy as np
import soundcard as sc

from orchestrator.audio.base import AudioCapture


class MicrophoneCapture(AudioCapture):
    """Microphone audio capture using SoundCard."""

    def __init__(
        self,
        samplerate: int = 44100,
        block_frames: int = 4410,
        *,
        microphone=None,
    ):
        self._samplerate = samplerate
        self._block_frames = block_frames
        self._microphone = (
            microphone if microphone is not None
            else sc.default_microphone()
        )

        if self._microphone is None:
            raise RuntimeError("No default microphone was found.")

        self._chunks = []
        self._stop_event = threading.Event()
        self._thread = None
        self._error = None
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise RuntimeError("Audio capture is already running.")

            self._chunks = []
            self._error = None
            self._stop_event.clear()

            self._thread = threading.Thread(
                target=self._record,
                daemon=True,
            )
            self._thread.start()

    def _record(self) -> None:
        try:
            with self._microphone.recorder(
                samplerate=self._samplerate,
                blocksize=self._block_frames,
            ) as recorder:
                while not self._stop_event.is_set():
                    chunk = recorder.record(numframes=self._block_frames)
                    if len(chunk) > 0:
                        self._chunks.append(chunk)

        except Exception as error:
            self._error = error

    def stop(self) -> bytes:
        with self._lock:
            if self._thread is None:
                raise RuntimeError("Audio capture has not been started.")

            thread = self._thread
            self._stop_event.set()

        thread.join()

        self._thread = None

        if self._error is not None:
            raise RuntimeError("Microphone recording failed.") from self._error

        if not self._chunks:
            raise RuntimeError("No audio was captured.")

        audio = np.concatenate(self._chunks, axis=0)
        audio = np.clip(audio, -1.0, 1.0)
        pcm = (audio * 32767).astype(np.int16)

        buffer = io.BytesIO()

        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(pcm.shape[1])
            wav.setsampwidth(2)
            wav.setframerate(self._samplerate)
            wav.writeframes(pcm.tobytes())

        return buffer.getvalue()
