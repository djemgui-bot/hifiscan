"""Calcul de l'accord personnalisé (courbe d'étirement) à partir de l'inharmonicité.

Méthode :
1. La3 (A4) est fixé au diapason.
2. L'octave de tempérament La2–La3 (A3–A4) est calculée : La2 par une octave
   « 4:2 » (ou le type choisi), puis division égale de cette octave étirée,
   plus les écarts du tempérament historique éventuel.
3. On étend vers l'aigu note par note : chaque note est placée pour que ses
   partiels coïncident avec ceux des notes déjà calculées en dessous (octave
   2q:q, double octave 4:1, douzième 3:1), avec des poids qui varient selon le
   registre.
4. Idem vers le grave, avec des octaves 6:3, 8:4… qui rendent les basses
   riches et claires.

Chaque type d'intervalle est un réglage continu : q = 2,5 signifie un mélange à
parts égales des octaves 4:2 et 6:3 (en cents).
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

import numpy as np

from . import temperaments
from .inharmonicity import InharmonicityModel
from .notes import A4_KEY, NUM_KEYS, default_partial, equal_freq, pitch_class

TEMPER_LOW = A4_KEY - 12   # A3


def _interp(points: list[tuple[float, float]], key: float) -> float:
    pts = sorted(points)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return float(np.interp(key, xs, ys))


@dataclass
class CurveParams:
    a4: float = 440.0
    temperament: str = "equal"
    temperament_root: int = 0          # classe de hauteur de la tonique (0 = Do)
    # type d'octave (q pour une octave 2q:q) aux points de contrôle
    oct_low_bass: float = 3.5          # La0  : entre 6:3 et 8:4
    oct_bass: float = 3.0              # Mi2  : 6:3
    oct_mid: float = 2.0               # La2–La4 : 4:2
    oct_treble: float = 1.5            # Do7  : mélange 2:1 / 4:2
    oct_top: float = 1.0               # Do8  : 2:1
    # poids des intervalles complémentaires (0..1)
    double_octave_treble: float = 0.35  # 4:1 dans l'aigu (atteint en haut du clavier)
    twelfth_treble: float = 0.0         # 3:1 dans l'aigu
    double_octave_bass: float = 0.25    # 4q:q dans le grave
    # étirement complémentaire libre (cents par octave, positif = plus large)
    stretch_bass: float = 0.0
    stretch_treble: float = 0.0
    offsets: dict = field(default_factory=dict)   # touche -> cents (retouches)

    def octave_q(self, key: float) -> float:
        return _interp([(1, self.oct_low_bass), (20, self.oct_bass), (TEMPER_LOW, self.oct_mid),
                        (A4_KEY + 12, self.oct_mid), (76, self.oct_treble), (88, self.oct_top)], key)

    def to_dict(self):
        d = asdict(self)
        d["offsets"] = {str(k): v for k, v in self.offsets.items()}
        return d

    @classmethod
    def from_dict(cls, d):
        d = dict(d)
        offs = {int(k): float(v) for k, v in d.pop("offsets", {}).items()}
        known = {f for f in cls.__dataclass_fields__}
        p = cls(**{k: v for k, v in d.items() if k in known})
        p.offsets = offs
        return p


def _c(r: float) -> float:
    return 1200.0 * math.log2(r)


class TuningCurve:
    """Fréquences fondamentales cibles des 88 touches."""

    def __init__(self, params: CurveParams | None = None, model: InharmonicityModel | None = None):
        self.params = params or CurveParams()
        self.model = model or InharmonicityModel()
        self.b = self.model.curve()                      # index 0 = touche 1
        self.f0 = np.zeros(NUM_KEYS)
        self._compute()

    # --- accès ---------------------------------------------------------
    def B(self, key: int) -> float:
        return float(self.b[key - 1])

    def fundamental(self, key: int) -> float:
        return float(self.f0[key - 1])

    def partial_target(self, key: int, n: int) -> float:
        b = self.B(key)
        return n * self.fundamental(key) * math.sqrt(1 + b * n * n)

    def cents_from_equal(self, key: int) -> float:
        """Écart de la fondamentale cible au tempérament égal théorique."""
        return _c(self.fundamental(key) / equal_freq(key, self.params.a4))

    def partial_cents_from_equal(self, key: int, n: int | None = None) -> float:
        """Écart du partiel accordé au n·f(égal) : la valeur que lirait un
        accordeur électronique ordinaire."""
        n = n or default_partial(key)
        return _c(self.partial_target(key, n) / (n * equal_freq(key, self.params.a4)))

    def table(self):
        rows = []
        for k in range(1, NUM_KEYS + 1):
            n = default_partial(k)
            rows.append({"key": k, "f0": self.fundamental(k), "b": self.B(k),
                         "cents": self.cents_from_equal(k), "partial": n,
                         "partial_freq": self.partial_target(k, n),
                         "partial_cents": self.partial_cents_from_equal(k, n)})
        return rows

    # --- calcul ----------------------------------------------------------
    def _pf(self, key: int, n: float) -> float:
        """Facteur d'inharmonicité sqrt(1+B n²) d'un partiel."""
        return math.sqrt(1 + self.B(key) * n * n)

    def _octave_cents(self, lower: int, upper: int, q: float, known: str) -> float:
        """Cents de la note inconnue relativement à 2^(±1) × note connue, pour une
        octave 2q:q (q fractionnaire = mélange linéaire en cents)."""
        q = max(1.0, q)
        q0, q1 = math.floor(q), math.ceil(q)
        w = q - q0

        def single(qq):
            # q·F_u·pf(u,q) = 2q·F_l·pf(l,2q)  =>  F_u/F_l = 2·pf(l,2q)/pf(u,q)
            return _c(self._pf(lower, 2 * qq) / self._pf(upper, qq))
        val = single(q0) if w == 0 else (1 - w) * single(q0) + w * single(q1)
        return val if known == "lower" else -val

    def _ratio_cents(self, lower: int, upper: int, p_low: float, p_up: float) -> float:
        """Cents de F_u/F_l au-delà du rapport nominal p_low/p_up."""
        return _c(self._pf(lower, p_low) / self._pf(upper, p_up))

    def _compute(self):
        p = self.params
        F = {}
        F[A4_KEY] = p.a4
        # La2 par une octave du type « médium »
        c = self._octave_cents(TEMPER_LOW, A4_KEY, p.octave_q(TEMPER_LOW + 6), known="upper")
        F[TEMPER_LOW] = p.a4 / 2 * 2 ** (c / 1200)
        offs = temperaments.offsets(p.temperament, p.temperament_root)
        ratio = F[A4_KEY] / F[TEMPER_LOW]
        for k in range(TEMPER_LOW + 1, A4_KEY):
            base = F[TEMPER_LOW] * ratio ** ((k - TEMPER_LOW) / 12)
            F[k] = base * 2 ** (offs[pitch_class(k)] / 1200)

        # vers l'aigu
        for k in range(A4_KEY + 1, NUM_KEYS + 1):
            lo = k - 12
            pos = (k - A4_KEY) / (NUM_KEYS - A4_KEY)          # 0..1
            w_dbl = p.double_octave_treble * max(0.0, (k - 64) / (NUM_KEYS - 64)) if k - 24 >= 1 else 0
            w_12 = p.twelfth_treble * pos
            w_oct = max(0.0, 1 - w_dbl - w_12)
            cand = w_oct * (math.log2(F[lo] * 2) * 1200 + self._octave_cents(lo, k, p.octave_q(k), "lower"))
            if w_dbl:
                cand += w_dbl * (math.log2(F[k - 24] * 4) * 1200 + self._ratio_cents(k - 24, k, 4, 1))
            if w_12:
                cand += w_12 * (math.log2(F[k - 19] * 3) * 1200 + self._ratio_cents(k - 19, k, 3, 1))
            stretch = p.stretch_treble * pos
            F[k] = 2 ** ((cand / (w_oct + w_dbl + w_12) + stretch) / 1200)

        # vers le grave
        for k in range(TEMPER_LOW - 1, 0, -1):
            up = k + 12
            q = p.octave_q(k)
            pos = (TEMPER_LOW - k) / (TEMPER_LOW - 1)
            w_dbl = p.double_octave_bass * pos if k + 24 <= NUM_KEYS else 0
            w_oct = 1 - w_dbl
            cand = w_oct * (math.log2(F[up] / 2) * 1200 + self._octave_cents(k, up, q, "upper"))
            if w_dbl:
                # partiel 4m de la note grave = partiel m de la double octave
                m = max(1.0, q / 2)
                m0, m1 = math.floor(m), math.ceil(m)
                fr = m - m0
                cd = (1 - fr) * self._ratio_cents(k, k + 24, 4 * m0, m0) + fr * self._ratio_cents(k, k + 24, 4 * m1, m1)
                cand += w_dbl * (math.log2(F[k + 24] / 4) * 1200 - cd)
            F[k] = 2 ** ((cand - p.stretch_bass * pos) / 1200)

        for k in range(1, NUM_KEYS + 1):
            self.f0[k - 1] = F[k] * 2 ** (p.offsets.get(k, 0.0) / 1200)


def beat_rate(curve: TuningCurve, lower: int, upper: int, p_low: int, p_up: int) -> float:
    """Battement (Hz) entre le partiel p_low de la note grave et p_up de l'aiguë."""
    return abs(curve.partial_target(lower, p_low) - curve.partial_target(upper, p_up))
