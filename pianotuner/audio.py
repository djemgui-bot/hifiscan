"""Sources audio : micro (sounddevice/PortAudio) ou piano virtuel de démonstration."""
from __future__ import annotations

import time

import numpy as np

from .inharmonicity import InharmonicityModel
from .notes import equal_freq
from .synth import VirtualPiano


def audio_available() -> tuple[bool, str]:
    try:
        import sounddevice  # noqa: F401
        return True, ""
    except Exception as exc:
        return False, str(exc)


def input_devices() -> list[tuple[int, str]]:
    ok, _ = audio_available()
    if not ok:
        return []
    import sounddevice as sd
    out = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            out.append((i, d["name"]))
    return out


class MicSource:
    """Entrée micro : les blocs sont poussés dans l'analyseur depuis le thread audio."""

    name = "Micro"

    def __init__(self, sink, device=None, sr: int = 48000):
        import sounddevice as sd
        self.sink = sink
        self.sr = sr
        self.stream = sd.InputStream(device=device, channels=1, samplerate=sr, blocksize=1024,
                                     dtype="float32", callback=self._cb)
        self.stream.start()

    def _cb(self, indata, frames, t, status):
        self.sink(indata[:, 0].copy())

    def poll(self):
        pass

    def close(self):
        try:
            self.stream.stop()
            self.stream.close()
        except Exception:
            pass


class VirtualSource:
    """Piano virtuel désaccordé : chaque touche a son propre écart et sa propre
    inharmonicité « réelle » (inconnue de l'accordeur), à mesurer puis accorder."""

    name = "Piano virtuel"

    def __init__(self, sink, sr: int = 48000, seed: int = 7):
        self.sink = sink
        self.sr = sr
        rng = np.random.default_rng(seed)
        self.true_model = InharmonicityModel({20: 3.5e-4, 30: 1.6e-4, 52: 6e-4, 76: 6e-3})
        # piano un peu bas, avec de la dispersion
        self.detune = {k: float(rng.normal(-8, 6)) for k in range(1, 89)}
        self.piano = VirtualPiano(sr)
        self._t = time.monotonic()
        self.key = 49

    def set_key(self, key: int, curve=None):
        self.key = key
        self._update()

    def _update(self):
        # hauteur absolue de la corde : tempérament égal + désaccord propre à la touche
        self.piano.detune_cents = self.detune[self.key]
        self.piano.set_note(self.key, equal_freq(self.key), self.true_model.b(self.key))

    def turn_pin(self, cents: float):
        """Tourner la cheville virtuelle de la note courante."""
        self.detune[self.key] += cents
        self.piano.detune_cents = self.detune[self.key]
        self.piano.strike_now()

    def poll(self):
        now = time.monotonic()
        n = int((now - self._t) * self.sr)
        if n > 0:
            n = min(n, self.sr)
            self._t = now
            self.sink(self.piano.read(n))

    def close(self):
        pass
