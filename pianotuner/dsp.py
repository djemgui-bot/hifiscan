"""Traitement du signal de précision : estimation des partiels au centième de cent.

Principe : un spectre FFT fortement complété de zéros localise grossièrement le
pic, puis le maximum de la transformée de Fourier à temps discret (DTFT) est
recherché par raffinements successifs. Pour une fenêtre réelle, |W(f)| est
symétrique : le maximum tombe exactement sur la fréquence du partiel, même quand
le son décroît (enveloppe exponentielle).
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np


@lru_cache(maxsize=32)
def blackman_harris(n: int) -> np.ndarray:
    k = np.arange(n)
    a = (0.35875, 0.48829, 0.14128, 0.01168)
    x = 2 * np.pi * k / (n - 1)
    return a[0] - a[1] * np.cos(x) + a[2] * np.cos(2 * x) - a[3] * np.cos(3 * x)


def next_pow2(n: int) -> int:
    return 1 << int(np.ceil(np.log2(max(2, n))))


class Spectrum:
    """Spectre d'un segment, réutilisable pour chercher plusieurs partiels."""

    def __init__(self, x: np.ndarray, sr: float, pad: int = 8):
        x = np.asarray(x, dtype=np.float64)
        self.sr = float(sr)
        self.n = len(x)
        w = blackman_harris(self.n)
        self.xw = (x - x.mean()) * w
        self.norm = 2.0 / w.sum()
        self.nfft = next_pow2(self.n * pad)
        self.mag = np.abs(np.fft.rfft(self.xw, self.nfft)) * self.norm
        self.df = self.sr / self.nfft
        self.t = np.arange(self.n) / self.sr
        self._db = None

    @property
    def db(self) -> np.ndarray:
        if self._db is None:
            self._db = 20 * np.log10(self.mag + 1e-12)
        return self._db

    def bin(self, f: float) -> int:
        return int(round(f / self.df))

    def dtft(self, freqs: np.ndarray) -> np.ndarray:
        """Module de la DTFT du segment fenêtré aux fréquences demandées."""
        freqs = np.atleast_1d(freqs)
        e = np.exp(-2j * np.pi * np.outer(freqs, self.t))
        return np.abs(e @ self.xw) * self.norm

    def floor_db(self, f: float, half_width: float) -> float:
        """Niveau médian du spectre autour de f (estimation du bruit local)."""
        lo = max(1, self.bin(f - half_width))
        hi = min(len(self.mag) - 1, self.bin(f + half_width))
        if hi <= lo:
            return -240.0
        return float(np.median(self.db[lo:hi]))

    def peak(self, f_lo: float, f_hi: float, refine: bool = True):
        """Pic le plus fort entre f_lo et f_hi. Renvoie (fréquence, amplitude) ou None."""
        lo = max(1, int(np.floor(f_lo / self.df)))
        hi = min(len(self.mag) - 2, int(np.ceil(f_hi / self.df)))
        if hi - lo < 2:
            return None
        seg = self.mag[lo:hi + 1]
        i = int(np.argmax(seg)) + lo
        if i <= lo or i >= hi:
            # maximum au bord : pas un vrai pic dans la bande
            if not (self.mag[i - 1] < self.mag[i] > self.mag[i + 1]):
                return None
        a, b, c = np.log(self.mag[i - 1:i + 2] + 1e-20)
        denom = a - 2 * b + c
        delta = 0.5 * (a - c) / denom if denom != 0 else 0.0
        f = (i + delta) * self.df
        if not refine:
            return f, float(self.mag[i])
        return self._refine(f)

    def _refine(self, f: float):
        # largeur d'un « vrai » bin (sans zéros) : la DTFT est lisse à cette échelle
        step = self.sr / self.n / 8.0
        for _ in range(3):
            grid = f + step * np.arange(-4, 5)
            m = self.dtft(grid)
            j = int(np.argmax(m))
            j = min(max(j, 1), len(grid) - 2)
            a, b, c = np.log(m[j - 1:j + 2] + 1e-20)
            denom = a - 2 * b + c
            delta = 0.5 * (a - c) / denom if denom != 0 else 0.0
            delta = float(np.clip(delta, -1, 1))
            f = grid[j] + delta * step
            step /= 6.0
        amp = float(self.dtft(np.array([f]))[0])
        return float(f), amp


def cents_ratio(c: float) -> float:
    return 2.0 ** (c / 1200.0)


def find_partial(spec: Spectrum, f_expected: float, search_cents: float = 50.0,
                 min_prominence_db: float = 10.0, refine: bool = True):
    """Cherche un partiel près de f_expected. Renvoie (f, amp, prominence_db) ou None."""
    if f_expected * cents_ratio(search_cents) >= spec.sr * 0.48:
        return None
    lo = f_expected / cents_ratio(search_cents)
    hi = f_expected * cents_ratio(search_cents)
    # la bande doit couvrir au moins quelques bins réels
    min_half = 2.5 * spec.sr / spec.n
    lo = min(lo, f_expected - min_half)
    hi = max(hi, f_expected + min_half)
    res = spec.peak(max(lo, 1.0), hi, refine=refine)
    if res is None:
        return None
    f, amp = res
    if not (lo <= f <= hi):
        return None
    floor = spec.floor_db(f, max(f_expected * 0.06, 6 * spec.sr / spec.n))
    prom = 20 * np.log10(amp + 1e-12) - floor
    if prom < min_prominence_db:
        return None
    return f, amp, float(prom)


def rms_db(x: np.ndarray) -> float:
    if len(x) == 0:
        return -200.0
    return float(10 * np.log10(np.mean(np.square(x, dtype=np.float64)) + 1e-20))


def demod_phase(x: np.ndarray, sr: float, f: float, start_sample: int) -> tuple[float, float]:
    """Phase (en cycles) et amplitude de x démodulé à f, en temps absolu.

    Base du stroboscope : si le partiel est exactement à f, la phase reste fixe ;
    s'il est trop haut de Δf, elle tourne de Δf cycles par seconde.
    """
    n = len(x)
    w = blackman_harris(n)
    t = (start_sample + np.arange(n)) / sr
    # réduction modulo 1 de f*t pour garder la précision sur de longues sessions
    ph = np.mod(f * t, 1.0)
    z = np.dot(x * w, np.exp(-2j * np.pi * ph)) * 2.0 / w.sum()
    return float(np.angle(z) / (2 * np.pi)), float(abs(z))


@dataclass
class Peak:
    freq: float
    amp: float
    prominence: float
