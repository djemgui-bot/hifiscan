"""Mesure et modélisation de l'inharmonicité des cordes.

Une corde raide ne vibre pas en série harmonique parfaite :
    f_n = n · f0 · sqrt(1 + B·n²)
B (coefficient d'inharmonicité) varie selon la note et le piano ; c'est lui qui
impose l'étirement de l'accord. On le mesure sur quelques notes, puis on
l'extrapole à tout le clavier.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import dsp
from .notes import NUM_KEYS, default_partial, equal_freq, max_partials


def partial_freq(f0: float, b: float, n: int | np.ndarray):
    return n * f0 * np.sqrt(1.0 + b * np.square(n))


def fit_partials(partials, weights=None) -> tuple[float, float, float]:
    """Ajuste (f0, B) sur des couples (n, f) par moindres carrés.

    (f_n/n)² = f0² + f0²·B·n²  est linéaire en n².
    Renvoie (f0, B, écart résiduel RMS en cents).
    """
    n = np.array([p[0] for p in partials], dtype=float)
    f = np.array([p[1] for p in partials], dtype=float)
    y = (f / n) ** 2
    w = np.ones_like(n) if weights is None else np.asarray(weights, float)
    if len(n) == 1:
        return float(f[0] / n[0]), 0.0, 0.0
    a = np.vstack([np.ones_like(n), n ** 2]).T
    sw = np.sqrt(w)
    coef, *_ = np.linalg.lstsq(a * sw[:, None], y * sw, rcond=None)
    f0sq, slope = coef
    if f0sq <= 0:
        f0sq = float(np.mean(y))
        slope = 0.0
    b = max(0.0, slope / f0sq)
    if slope < 0:  # B négatif impossible physiquement : f0 seul
        f0sq = float(np.average(y, weights=w))
    f0 = math.sqrt(f0sq)
    resid = 1200 * np.log2(f / partial_freq(f0, b, n))
    return f0, b, float(np.sqrt(np.mean(resid ** 2)))


@dataclass
class NoteMeasurement:
    key: int
    f0: float
    b: float
    partials: list = field(default_factory=list)   # [(n, f, amplitude_dB)]
    residual_cents: float = 0.0
    date: str = ""

    @property
    def quality(self) -> float:
        """Indice 0..1 : nombre de partiels et cohérence de l'ajustement."""
        q_n = min(1.0, len(self.partials) / 6.0)
        q_r = 1.0 / (1.0 + self.residual_cents / 0.5)
        return round(q_n * q_r, 3)

    def to_dict(self):
        return {"key": self.key, "f0": self.f0, "b": self.b,
                "partials": [list(p) for p in self.partials],
                "residual_cents": self.residual_cents, "date": self.date}

    @classmethod
    def from_dict(cls, d):
        return cls(key=int(d["key"]), f0=float(d["f0"]), b=float(d["b"]),
                   partials=[tuple(p) for p in d.get("partials", [])],
                   residual_cents=float(d.get("residual_cents", 0.0)),
                   date=d.get("date", ""))


def measure_note(x: np.ndarray, sr: float, key: int, f0_guess: float | None = None,
                 b_guess: float | None = None, search_cents: float = 70.0) -> NoteMeasurement | None:
    """Mesure f0 et B d'une note à partir d'un segment audio (après l'attaque)."""
    if f0_guess is None:
        f0_guess = equal_freq(key)
    if b_guess is None:
        b_guess = InharmonicityModel().b(key)
    spec = dsp.Spectrum(x, sr, pad=4)
    nmax = max_partials(key)

    # 1. partiel d'ancrage : celui qu'on accorderait, cherché largement
    anchor = None
    for n in dict.fromkeys([default_partial(key), 2, 1, 3, 4]):
        if n > nmax:
            continue
        r = dsp.find_partial(spec, partial_freq(f0_guess, b_guess, n), search_cents, 12.0)
        if r:
            anchor = (n, r)
            break
    if anchor is None:
        return None
    n_a, (f_a, amp_a, _) = anchor
    f0 = f_a / (n_a * math.sqrt(1 + b_guess * n_a ** 2))
    b = b_guess

    # 2. partiels successifs, avec prédiction mise à jour
    found = {n_a: (f_a, amp_a)}
    for n in range(1, nmax + 1):
        if n in found:
            continue
        pred = partial_freq(f0, b, n)
        if pred > sr * 0.45 or pred > 12000:
            break
        # incertitude : plus large tant que B n'est pas établi
        win = 12.0 + (40.0 if len(found) < 3 else 6.0) * (n / max(1, n_a)) ** 2 * b * 1000
        win = min(max(win, 12.0), 60.0)
        r = dsp.find_partial(spec, pred, win, 9.0)
        if r is None:
            continue
        found[n] = (r[0], r[1])
        if len(found) >= 3:
            f0, b, _ = fit_partials([(k, v[0]) for k, v in found.items()])
        elif len(found) == 2:
            # deux partiels : f0 seulement, B conservé
            ks = sorted(found)
            f0 = np.mean([found[k][0] / (k * math.sqrt(1 + b * k * k)) for k in ks])

    # 3. ajustement final avec rejet des valeurs aberrantes
    pts = sorted((k, v[0], v[1]) for k, v in found.items())
    for _ in range(3):
        if len(pts) < 2:
            break
        f0, b, res = fit_partials([(p[0], p[1]) for p in pts], [p[2] for p in pts])
        dev = [abs(1200 * math.log2(p[1] / partial_freq(f0, b, p[0]))) for p in pts]
        worst = int(np.argmax(dev))
        if dev[worst] > max(3 * res, 1.5) and len(pts) > 3:
            pts.pop(worst)
        else:
            break
    if len(pts) >= 2:
        f0, b, res = fit_partials([(p[0], p[1]) for p in pts], [p[2] for p in pts])
    else:
        n1, f1, _ = pts[0]
        f0, b, res = f1 / (n1 * math.sqrt(1 + b * n1 * n1)), b, 0.0
    return NoteMeasurement(key=key, f0=float(f0), b=float(b),
                           partials=[(int(p[0]), round(float(p[1]), 5),
                                      round(20 * math.log10(p[2] + 1e-12), 1)) for p in pts],
                           residual_cents=round(res, 3))


# Valeurs typiques d'un piano de concert moyen (modèle par défaut).
DEFAULT_BREAK_KEY = 26          # zone de B minimal (transition cordes filées / acier)
DEFAULT_B_MIN = 1.2e-4
DEFAULT_TREBLE_SLOPE = 0.0815   # ln B par demi-ton dans l'aigu (B ×2 tous les ~8,5 demi-tons)
DEFAULT_BASS_SLOPE = 0.064      # ln B par demi-ton en descendant dans le grave


class InharmonicityModel:
    """B(touche) = exp(max(droite_grave, droite_aigu)) ajustée sur les mesures.

    Chaque droite est ajustée sur les mesures de sa zone ; avec une seule mesure
    on garde la pente typique, sans mesure on garde le modèle par défaut.
    """

    def __init__(self, measurements: dict[int, float] | None = None,
                 weights: dict[int, float] | None = None,
                 break_key: int = DEFAULT_BREAK_KEY):
        self.break_key = break_key
        self.measurements = dict(measurements or {})
        lb = math.log(DEFAULT_B_MIN)
        # droites : ln B = a + s·(k - break)
        self.treble = (lb, DEFAULT_TREBLE_SLOPE)
        self.bass = (lb, -DEFAULT_BASS_SLOPE)
        weights = weights or {}
        tre = {k: v for k, v in self.measurements.items() if k >= break_key and v > 0}
        bas = {k: v for k, v in self.measurements.items() if k < break_key and v > 0}
        self.treble = self._fit(tre, weights, self.treble, (0.03, 0.14))
        self.bass = self._fit(bas, weights, self.bass, (-0.15, -0.0))
        if not bas and tre:
            # pas de mesure dans le grave : on accroche la droite grave au minimum aigu
            a_t = self.treble[0]
            self.bass = (a_t, self.bass[1])

    def _fit(self, pts, weights, default, slope_bounds):
        if not pts:
            return default
        ks = np.array(sorted(pts), dtype=float)
        ys = np.log([pts[int(k)] for k in ks])
        ws = np.array([weights.get(int(k), 1.0) for k in ks]) + 1e-6
        x = ks - self.break_key
        if len(ks) >= 2 and np.ptp(ks) >= 6:
            s, a = np.polyfit(x, ys, 1, w=np.sqrt(ws))
            # on tempère la pente vers la valeur typique si l'étendue est faible
            span = np.ptp(ks)
            alpha = min(1.0, span / 24.0)
            s = alpha * s + (1 - alpha) * default[1]
            s = float(np.clip(s, *slope_bounds))
        else:
            s = default[1]
        a = float(np.average(ys - s * x, weights=ws))
        return a, s

    def ln_b(self, key: float) -> float:
        x = key - self.break_key
        return max(self.treble[0] + self.treble[1] * x, self.bass[0] + self.bass[1] * x)

    def b(self, key: float) -> float:
        return math.exp(self.ln_b(key))

    def curve(self) -> np.ndarray:
        return np.array([self.b(k) for k in range(1, NUM_KEYS + 1)])
