
import threading
from collections.abc import Callable

import numpy as np
import soundcard as sc
from scipy.signal import resample_poly
import traceback

from orchestrator.audio.base import AudioCapture


class MicrophoneCapture(AudioCapture):
    """Streaming microphone capture using SoundCard."""

    def __init__(
        self,
        samplerate: int = 44100,
        target_samplerate: int = 16000,
        block_frames: int = 4410,
        *,
        microphone=None,
    ):
        self._samplerate = samplerate
        self._target_samplerate = target_samplerate
        self._block_frames = block_frames

        self._microphone = (
            microphone if microphone is not None
            else sc.default_microphone()
        )

        if self._microphone is None:
            raise RuntimeError("No default microphone was found.")

        self._on_audio_chunk = None
        self._stop_event = threading.Event()
        self._thread = None
        self._error = None
        self._lock = threading.Lock()

    def start(self, on_audio_chunk: Callable[[bytes], None]) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise RuntimeError("Audio capture is already running.")

            self._on_audio_chunk = on_audio_chunk
            self._error = None
            self._stop_event.clear()

            self._thread = threading.Thread(
                target=self._record,
                daemon=True,
            )
            self._thread.start()

    def _record(self) -> None:
        stage = "opening_recorder"

        try:
            with self._microphone.recorder(
                samplerate=self._samplerate,
                blocksize=self._block_frames,
            ) as recorder:

                while not self._stop_event.is_set():
                    stage = "recording"
                    audio = recorder.record(
                        numframes=self._block_frames
                    )

                    if len(audio) == 0:
                        continue

                    stage = "processing_audio"

                    # Estéreo -> mono
                    mono = audio.mean(axis=1)

                    # Remuestreo a 16 kHz
                    resampled = resample_poly(
                        mono,
                        self._target_samplerate,
                        self._samplerate,
                    )

                    # float32 -> PCM int16
                    pcm = (
                        np.clip(resampled, -1.0, 1.0) * 32767
                    ).astype(np.int16)

                    stage = "sending_audio_to_callback"
                    self._on_audio_chunk(pcm.tobytes())

        except Exception as error:
            print(f"[AUDIO ERROR] Etapa: {stage}")
            print(f"[AUDIO ERROR] Tipo: {type(error).__name__}")
            print(f"[AUDIO ERROR] Detalle: {error}")
            traceback.print_exc()
            self._error = error

    def stop(self) -> None:
        with self._lock:
            if self._thread is None:
                return

            thread = self._thread
            self._stop_event.set()

        thread.join()

        with self._lock:
            if self._thread is thread:
                self._thread = None
                self._on_audio_chunk = None

        if self._error is not None:
            raise RuntimeError("Audio recording failed.") from self._error
