import soundcard as sc

from orchestrator.audio.microphone import MicrophoneCapture


class SystemAudioCapture(MicrophoneCapture):
    """System audio capture using the default speaker loopback."""

    def __init__(
        self,
        samplerate: int = 44100,
        block_frames: int = 4410,
    ):
        speaker = sc.default_speaker()

        if speaker is None:
            raise RuntimeError("No default speaker was found.")

        loopback = sc.get_microphone(
            id=str(speaker.name),
            include_loopback=True,
        )

        if loopback is None:
            raise RuntimeError("Could not access default speaker loopback.")

        super().__init__(
            samplerate=samplerate,
            block_frames=block_frames,
            microphone=loopback,
        )
