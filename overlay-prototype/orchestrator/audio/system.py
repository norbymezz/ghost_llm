import soundcard as sc

from orchestrator.audio.microphone import MicrophoneCapture


class SystemAudioCapture(MicrophoneCapture):
    """System audio capture using the default speaker loopback."""

    def __init__(
        self,
        samplerate: int = 44100,
        block_frames: int = 4410,
    ):
        super().__init__(samplerate, block_frames)
        self._microphone = sc.get_microphone(
            id=str(sc.default_speaker().name),
            include_loopback=True,
        )
