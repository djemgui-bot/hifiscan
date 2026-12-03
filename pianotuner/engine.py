"""Moteur d'analyse en temps réel, indépendant de l'interface graphique.

- tampon circulaire alimenté par l'entrée audio (thread audio) ;
- lecture de l'écart en cents du partiel visé et des phases stroboscopiques ;
- détection automatique de la note jouée (changement de note automatique) ;
- capture d'une note pour la mesure d'inharmonicité.
"""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field

import numpy as np

from . import dsp
from .curve import TuningCurve
from .inharmonicity import NoteMeasurement, measure_note
from .notes import NUM_KEYS, default_partial


class RingBuffer:
    def __init__(self, size: int):
        self.buf = np.zeros(size, dtype=np.float32)
        self.size = size
        self.total = 0          # nombre total d'échantillons reçus
        self.lock = threading.Lock()

    def push(self, x: np.ndarray):
        x = np.asarray(x, dtype=np.float32).ravel()
        with self.lock:
            n = len(x)
            if n >= self.size:
                self.buf[:] = x[-self.size:]
            else:
                i = self.total % self.size
                e = min(n, self.size - i)
                self.buf[i:i + e] = x[:e]
                self.buf[:n - e] = x[e:]
            self.total += n

    def last(self, n: int) -> tuple[np.ndarray, int]:
        """Les n derniers échantillons et l'indice absolu du premier."""
        with self.lock:
            n = min(n, self.size, self.total)
            i = self.total % self.size
            if n <= i:
                out = self.buf[i - n:i].copy()
            else:
                out = np.concatenate([self.buf[self.size - (n - i):], self.buf[:i]])
            return out, self.total - n

    def range(self, start: int, end: int) -> np.ndarray | None:
        """Échantillons [start, end) en indices absolus, s'ils sont encore disponibles."""
        with self.lock:
            if end > self.total or start < self.total - self.size or end <= start:
                return None
            idx = np.arange(start, end) % self.size
            return self.buf[idx].copy()


@dataclass
class Band:
    partial: int
    target: float
    cents: float | None = None
    phase: float = 0.0
    amp: float = 0.0
    dfreq: float = 0.0


@dataclass
class Reading:
    time: float
    key: int
    partial: int
    target: float
    level_db: float
    signal: bool
    cents: float | None = None
    freq: float | None = None
    bands: list = field(default_factory=list)
    detected_key: int | None = None


class Analyzer:
    """Analyse continue d'un flux audio pour l'accord note par note."""

    def __init__(self, sr: float = 48000, curve: TuningCurve | None = None):
        self.sr = float(sr)
        self.ring = RingBuffer(int(self.sr * 6))
        self.curve = curve or TuningCurve()
        self.key = 49
        self.partial: int | None = None       # None = partiel par défaut
        self.extra_cents: dict[int, float] = {}  # surtension (montée de diapason)
        self.search_cents = 60.0
        self.gate_db = -62.0
        self.noise_db = -90.0
        self.auto_switch = True
        self.auto_range = 3
        self._candidate = None
        self._candidate_count = 0
        self._prev_level = -200.0
        self._onset_sample = None
        # mesure
        self._measure_key = None
        self._measure_onset = None
        self.last_measurement: NoteMeasurement | None = None
        self._measure_cb = None

    # --- configuration --------------------------------------------------
    def set_curve(self, curve: TuningCurve):
        self.curve = curve

    def set_key(self, key: int):
        self.key = int(min(max(key, 1), NUM_KEYS))
        self._candidate = None

    def current_partial(self) -> int:
        return self.partial or default_partial(self.key)

    def target(self, key: int | None = None, n: int | None = None) -> float:
        key = key or self.key
        n = n or (self.current_partial() if key == self.key else default_partial(key))
        f = self.curve.partial_target(key, n)
        return f * 2 ** (self.extra_cents.get(key, 0.0) / 1200)

    def push(self, x: np.ndarray):
        self.ring.push(x)

    # --- mesure d'inharmonicité ----------------------------------------
    def arm_measurement(self, key: int, callback=None):
        """La prochaine attaque sur cette note sera mesurée."""
        self._measure_key = key
        self._measure_onset = None
        self._measure_cb = callback

    def cancel_measurement(self):
        self._measure_key = None
        self._measure_onset = None

    @property
    def measuring(self) -> bool:
        return self._measure_key is not None

    def _measure_duration(self, key: int) -> float:
        return 2.0 if key < 30 else (1.4 if key < 60 else 0.8)

    def _service_measurement(self, onset: bool, total: int):
        if self._measure_key is None:
            return
        if self._measure_onset is None:
            if onset:
                self._measure_onset = total
            return
        start = self._measure_onset + int(0.12 * self.sr)       # on saute l'impact du marteau
        end = start + int(self._measure_duration(self._measure_key) * self.sr)
        if self.ring.total < end:
            return
        x = self.ring.range(start, end)
        key = self._measure_key
        self._measure_key = None
        res = None
        if x is not None:
            res = measure_note(x, self.sr, key, f0_guess=self.curve.fundamental(key),
                               b_guess=self.curve.B(key), search_cents=max(70.0, self.search_cents))
            if res is not None:
                res.date = time.strftime("%Y-%m-%d %H:%M")
        self.last_measurement = res
        if self._measure_cb:
            self._measure_cb(key, res)

    # --- détection de la note -----------------------------------------
    def detect_key(self, spec: dsp.Spectrum, candidates) -> tuple[int | None, float]:
        """Note la plus probable parmi les candidates (score harmonique)."""
        best, best_score, second = None, -1e9, -1e9
        for k in candidates:
            if not 1 <= k <= NUM_KEYS:
                continue
            f0 = self.curve.fundamental(k) * 2 ** (self.extra_cents.get(k, 0) / 1200)
            b = self.curve.B(k)
            score, cnt = 0.0, 0
            for n in range(1, 9):
                fn = n * f0 * math.sqrt(1 + b * n * n)
                if fn > min(self.sr * 0.45, 9000):
                    break
                if fn < 25:
                    continue
                lo, hi = fn * 2 ** (-35 / 1200), fn * 2 ** (35 / 1200)
                p = spec.peak(lo, hi, refine=False)
                cnt += 1
                if p is None:
                    score -= 3
                    continue
                prom = 20 * math.log10(p[1] + 1e-12) - spec.floor_db(fn, max(f0 * 0.5, 15))
                score += min(prom, 40) / 10.0
            if cnt:
                score /= cnt
            if score > best_score:
                best, second, best_score = k, best_score, score
            elif score > second:
                second = score
        return best, best_score - second

    # --- traitement principal ----------------------------------------
    def process(self) -> Reading:
        now = time.monotonic()
        key = self.key
        n = self.current_partial()
        target = self.target()
        blk, blk_start = self.ring.last(int(self.sr * 0.05))
        level = dsp.rms_db(blk)
        total = self.ring.total
        # suivi du bruit de fond (descend vite, monte lentement)
        if level < self.noise_db:
            self.noise_db = level
        else:
            self.noise_db += 0.002 * (level - self.noise_db)
        recent = self._onset_sample is not None and total - self._onset_sample < 0.3 * self.sr
        onset = level > self._prev_level + 6 and level > self.gate_db and not recent
        self._prev_level = level
        if onset:
            self._onset_sample = total
        signal = level > max(self.gate_db, self.noise_db + 10)
        self._service_measurement(onset, total)

        reading = Reading(time=now, key=key, partial=n, target=target, level_db=level, signal=signal)
        if not signal:
            return reading

        win = 0.4 if target > 250 else 0.6
        if self._onset_sample is not None:
            # la fenêtre ne doit pas chevaucher l'attaque (transitoire du marteau)
            since = (total - self._onset_sample) / self.sr - 0.03
            win = min(win, since)
        if win < 0.1:
            return reading
        x, start = self.ring.last(int(self.sr * win))
        if len(x) < self.sr * 0.1:
            return reading
        spec = dsp.Spectrum(x, self.sr, pad=8)

        # changement de note automatique, juste après une attaque
        if self.auto_switch and self._onset_sample is not None:
            since = (total - self._onset_sample) / self.sr
            if 0.08 < since < 1.0:
                cands = range(key - self.auto_range, key + self.auto_range + 1)
                det, margin = self.detect_key(dsp.Spectrum(x[-int(self.sr * 0.25):], self.sr, 4), cands)
                reading.detected_key = det
                if det is not None and det != key and margin > 0.4:
                    if det == self._candidate:
                        self._candidate_count += 1
                    else:
                        self._candidate, self._candidate_count = det, 1
                    if self._candidate_count >= 2:
                        self.set_key(det)
                        self.partial = None
                        key, n, target = self.key, self.current_partial(), self.target()
                        reading.key, reading.partial, reading.target = key, n, target
                elif det == key:
                    self._candidate = None

        bands = []
        for m in (n, 2 * n, 3 * n):
            ft = self.target(key, m) if m != n else target
            if ft > self.sr * 0.45:
                continue
            band = Band(partial=m, target=ft)
            r = dsp.find_partial(spec, ft, self.search_cents, 8.0, refine=False)
            if r is not None:
                band.cents = 1200 * math.log2(r[0] / ft)
                band.dfreq = r[0] - ft
                ph, amp = dsp.demod_phase(x[-int(self.sr * 0.1):], self.sr, ft, start + len(x) - int(self.sr * 0.1))
                band.phase, band.amp = ph, amp
            bands.append(band)
        reading.bands = bands
        if bands and bands[0].cents is not None:
            reading.cents = bands[0].cents
            reading.freq = target * 2 ** (reading.cents / 1200)
        return reading


def analyze_file(x: np.ndarray, sr: float, key: int, curve: TuningCurve | None = None):
    """Mesure hors ligne d'une note enregistrée (début du fichier = attaque)."""
    curve = curve or TuningCurve()
    env = np.abs(x)
    hop = int(sr * 0.01)
    lv = np.array([env[i:i + hop].max() for i in range(0, len(env) - hop, hop)])
    start = int(np.argmax(lv > lv.max() * 0.3)) * hop + int(0.12 * sr)
    dur = 2.0 if key < 30 else (1.4 if key < 60 else 0.8)
    seg = x[start:start + int(dur * sr)]
    return measure_note(seg, sr, key, curve.fundamental(key), curve.B(key))
