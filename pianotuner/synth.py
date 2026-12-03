"""Synthèse de sons de piano inharmoniques (tests, démonstration, piano virtuel)."""
from __future__ import annotations

import numpy as np

from .inharmonicity import partial_freq


def piano_tone(f0: float, b: float, sr: float = 48000, duration: float = 2.0,
               n_partials: int | None = None, decay: float = 1.2, unison_cents=(0.0,),
               noise_db: float = -80.0, seed: int | None = 0, t0: float = 0.0) -> np.ndarray:
    """Note de piano simplifiée : partiels inharmoniques décroissants, cordes
    d'unisson éventuellement désaccordées (en cents), bruit de fond."""
    rng = np.random.default_rng(seed)
    t = t0 + np.arange(int(sr * duration)) / sr
    if n_partials is None:
        n_partials = int(min(40, (sr * 0.45) // max(f0, 1)))
    out = np.zeros_like(t)
    for n in range(1, n_partials + 1):
        fn = partial_freq(f0, b, n)
        if fn >= sr * 0.45:
            break
        amp = 1.0 / n ** 0.9 if f0 > 100 else 1.0 / (1 + abs(n - 4) * 0.4)
        tau = decay / (1 + 0.15 * n)
        env = np.exp(-(t - t0) / tau)
        for i, uc in enumerate(unison_cents):
            ph = rng.uniform(0, 2 * np.pi)
            out += amp / len(unison_cents) * env * np.sin(2 * np.pi * fn * 2 ** (uc / 1200) * t + ph)
    out /= max(1e-9, np.max(np.abs(out)))
    out *= 0.5
    if noise_db > -200:
        out += rng.normal(0, 10 ** (noise_db / 20), len(out))
    return out.astype(np.float32)


class VirtualPiano:
    """Piano virtuel désaccordé, frappé à intervalles réguliers (mode démo)."""

    def __init__(self, sr: float = 48000):
        self.sr = sr
        self.key = 49
        self.f0 = 440.0
        self.b = 0.0004
        self.detune_cents = 0.0
        self.restrike = 2.5
        self._pos = 0
        self._note = np.zeros(0, dtype=np.float32)
        self._n = 0

    def set_note(self, key: int, f0: float, b: float):
        if key != self.key:
            self._pos = len(self._note)  # nouvelle frappe immédiate
        self.key, self.f0, self.b = key, f0, b

    def _strike(self):
        f = self.f0 * 2 ** (self.detune_cents / 1200)
        decay = 3.0 if f < 200 else 1.5
        self._note = piano_tone(f, self.b, self.sr, self.restrike, decay=decay,
                                unison_cents=(0.0, 0.25), noise_db=-75, seed=self._n)
        self._n += 1
        self._pos = 0

    def strike_now(self):
        self._pos = len(self._note)

    def read(self, n: int) -> np.ndarray:
        out = np.empty(n, dtype=np.float32)
        i = 0
        while i < n:
            if self._pos >= len(self._note):
                self._strike()
            m = min(n - i, len(self._note) - self._pos)
            out[i:i + m] = self._note[self._pos:self._pos + m]
            self._pos += m
            i += m
        return out
