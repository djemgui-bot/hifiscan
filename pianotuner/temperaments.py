"""Tempéraments : construits à partir de la répartition du comma sur les quintes.

Chaque tempérament est décrit par la fraction de comma retirée à chaque quinte du
cycle Do-Sol-Ré-La-Mi-Si-Fa#-Do#-Sol#-Ré#-La#-Fa(-Do). La dernière quinte non
spécifiée (« loup ») reçoit le reste pour fermer le cycle.
"""
from __future__ import annotations

import math

PURE_FIFTH = 1200 * math.log2(1.5)           # 701.955 c
PC = 12 * PURE_FIFTH - 7 * 1200               # comma pythagoricien 23.46 c
SC = 1200 * math.log2(81 / 80)                # comma syntonique 21.51 c
SCHISMA = PC - SC

# ordre du cycle des quintes en classes de hauteur (0 = Do)
CYCLE = [0, 7, 2, 9, 4, 11, 6, 1, 8, 3, 10, 5]
_FIFTH_NAMES = ["C-G", "G-D", "D-A", "A-E", "E-B", "B-F#", "F#-C#", "C#-G#",
                "G#-D#", "D#-A#", "A#-F", "F-C"]


def _from_fifths(temper: dict[str, float], wolf: str) -> list[float]:
    """Calcule les écarts au tempérament égal (cents, La = 0) par classe de hauteur."""
    t = [temper.get(name, 0.0) for name in _FIFTH_NAMES]
    wi = _FIFTH_NAMES.index(wolf)
    t[wi] = PC - (sum(t) - t[wi])
    pitch = {0: 0.0}
    for i in range(11):
        a, b = CYCLE[i], CYCLE[i + 1]
        pitch[b] = (pitch[a] + PURE_FIFTH - t[i]) % 1200
    dev = [pitch[pc] - 100 * pc for pc in range(12)]
    dev = [((d + 600) % 1200) - 600 for d in dev]
    ref = dev[9]
    return [round(d - ref, 3) for d in dev]


def _q(names, amount):
    return {n: amount for n in names}


TEMPERAMENTS: dict[str, dict] = {
    "equal": {"label": "Égal (moderne)",
              "offsets": [0.0] * 12},
    "werckmeister3": {"label": "Werckmeister III",
                      "offsets": _from_fifths({**_q(["C-G", "G-D", "D-A", "B-F#"], PC / 4)}, "F-C")},
    "kirnberger3": {"label": "Kirnberger III",
                    "offsets": _from_fifths({**_q(["C-G", "G-D", "D-A", "A-E"], SC / 4),
                                             "F#-C#": SCHISMA}, "F-C")},
    "vallotti": {"label": "Vallotti",
                 "offsets": _from_fifths(_q(["F-C", "C-G", "G-D", "D-A", "A-E", "E-B"], PC / 6), "A#-F")},
    "young2": {"label": "Young II",
               "offsets": _from_fifths(_q(["C-G", "G-D", "D-A", "A-E", "E-B", "B-F#"], PC / 6), "A#-F")},
    "kellner": {"label": "Kellner (Bach)",
                "offsets": _from_fifths(_q(["C-G", "G-D", "D-A", "A-E", "B-F#"], PC / 5), "F-C")},
    "meantone14": {"label": "Mésotonique 1/4 de comma",
                   "offsets": _from_fifths(_q(["C-G", "G-D", "D-A", "A-E", "E-B", "B-F#", "F#-C#",
                                               "C#-G#", "D#-A#", "A#-F", "F-C"], SC / 4), "G#-D#")},
    "meantone16": {"label": "Mésotonique 1/6 de comma",
                   "offsets": _from_fifths(_q(["C-G", "G-D", "D-A", "A-E", "E-B", "B-F#", "F#-C#",
                                               "C#-G#", "D#-A#", "A#-F", "F-C"], SC / 6), "G#-D#")},
    "pythagorean": {"label": "Pythagoricien",
                    "offsets": _from_fifths({}, "G#-D#")},
}


def offsets(name: str, root_pc: int = 0) -> list[float]:
    """Écarts (cents) par classe de hauteur, transposés pour que le tempérament
    soit construit sur la tonique root_pc (0 = Do), toujours normalisés à La = 0."""
    base = TEMPERAMENTS.get(name, TEMPERAMENTS["equal"])["offsets"]
    if root_pc == 0:
        return list(base)
    sh = [base[(pc - root_pc) % 12] for pc in range(12)]
    return [round(v - sh[9], 3) for v in sh]
