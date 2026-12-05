import soundcard as sc
import numpy as np

speaker = sc.default_speaker()
loopback = sc.get_microphone(
    id=str(speaker.name),
    include_loopback=True,
)

print("Capturando:", loopback.name)

with loopback.recorder(samplerate=44100, blocksize=4410) as recorder:
    for i in range(10):
        audio = recorder.record(numframes=4410)
        rms = np.sqrt(np.mean(audio**2))
        peak = np.max(np.abs(audio))
        print(f"{i}: RMS={rms:.6f} PEAK={peak:.6f}")
