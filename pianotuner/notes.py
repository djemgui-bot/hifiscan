"""Clavier du piano : numérotation des touches, noms des notes, fréquences.

Les touches sont numérotées de 1 (La0 / A0) à 88 (Do8 / C8) ; la touche 49 est
le La du diapason (A4, La3 en notation française).
"""
from __future__ import annotations

import re

NUM_KEYS = 88
A4_KEY = 49

_ANGLO = ["A", "A#", "B", "C", "C#", "D", "D#", "E", "F", "F#", "G", "G#"]
_LATIN = ["La", "La#", "Si", "Do", "Do#", "Ré", "Ré#", "Mi", "Fa", "Fa#", "Sol", "Sol#"]

# Classe de hauteur (0 = Do) de chaque touche : la touche 1 est un La (9).
def pitch_class(key: int) -> int:
    return (key + 8) % 12


def octave(key: int) -> int:
    """Octave en notation internationale (C4 = Do central)."""
    return (key + 8) // 12


def is_black(key: int) -> bool:
    return pitch_class(key) in (1, 3, 6, 8, 10)


def key_name(key: int, notation: str = "anglo") -> str:
    """Nom d'une touche : 'A4' (anglo) ou 'La3' (latin, octave française)."""
    idx = (key - 1) % 12
    if notation == "latin":
        return f"{_LATIN[idx]}{octave(key) - 1}"
    return f"{_ANGLO[idx]}{octave(key)}"


_FLATS = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#",
          "Réb": "Do#", "Mib": "Ré#", "Solb": "Fa#", "Lab": "Sol#", "Sib": "La#",
          "Reb": "Do#"}


def parse_key(text: str) -> int:
    """Convertit 'A4', 'C#5', 'Bb3', 'La3', 'Ré#4' ou '49' en numéro de touche."""
    text = text.strip()
    if text.isdigit():
        k = int(text)
        if 1 <= k <= NUM_KEYS:
            return k
        raise ValueError(f"touche hors clavier : {text}")
    m = re.fullmatch(r"([A-Za-zé]+[#b]?)(-?\d)", text)
    if not m:
        raise ValueError(f"nom de note invalide : {text}")
    name, octv = m.group(1), int(m.group(2))
    name = name[0].upper() + name[1:]
    name = _FLATS.get(name, name)
    if name.replace("Re", "Ré") in _LATIN:
        name = name.replace("Re", "Ré")
    if name in _ANGLO:
        idx = _ANGLO.index(name)
    elif name in _LATIN:
        idx = _LATIN.index(name)
        octv += 1
    else:
        raise ValueError(f"nom de note invalide : {text}")
    # idx est relatif à La ; on retrouve l'octave internationale.
    for k in range(idx + 1, NUM_KEYS + 1, 12):
        if octave(k) == octv:
            return k
    raise ValueError(f"note hors clavier : {text}")


def equal_freq(key: int, a4: float = 440.0) -> float:
    """Fréquence en tempérament égal non étiré."""
    return a4 * 2.0 ** ((key - A4_KEY) / 12.0)


def default_partial(key: int) -> int:
    """Partiel affiché par défaut pour accorder une touche (comme sur un accordeur
    stroboscopique professionnel : partiels élevés dans les basses)."""
    if key <= 11:
        return 6
    if key <= 23:
        return 4
    if key <= 32:
        return 3
    if key <= 44:
        return 2
    return 1


def max_partials(key: int) -> int:
    """Nombre de partiels recherchés lors d'une mesure d'inharmonicité."""
    if key <= 20:
        return 16
    if key <= 40:
        return 12
    if key <= 60:
        return 8
    if key <= 72:
        return 5
    return 3


def cents(f: float, ref: float) -> float:
    import math
    return 1200.0 * math.log2(f / ref)
