#!/usr/bin/env python3
"""Courbe d'accord « chantant » pour l'appli PianoMeter.

Un accord « chantant » étire davantage les aigus qu'un accord standard : les
notes hautes sont un peu plus hautes que le tempérament égal théorique, ce qui
les rend brillantes et leur fait « porter » la mélodie au-dessus de
l'accompagnement. Les basses sont abaissées modérément pour rester rondes et
justes avec le médium.

Le script calcule, pour les 88 touches, l'écart en cents par rapport au
tempérament égal (La4 = 440 Hz par défaut) et la fréquence cible. On saisit
ensuite ces écarts dans PianoMeter (courbe / décalages personnalisés), ou on
s'en sert pour régler l'étirement des aigus et des basses de l'appli.

Usage :
    python3 style_chantant.py                  # tableau des 88 touches
    python3 style_chantant.py --intensite 1.2  # aigus encore plus chantants
    python3 style_chantant.py --la 442         # diapason à 442 Hz
    python3 style_chantant.py --csv > chantant.csv
"""

import argparse
import csv
import sys

NOMS = ["Do", "Do#", "Ré", "Ré#", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La",
        "La#", "Si"]
INDEX_LA4 = 49  # touche n° 49 du piano = La4


def nom_note(touche):
    """Touche 1..88 -> nom français avec octave (touche 1 = La0)."""
    midi = touche + 20
    return f"{NOMS[midi % 12]}{midi // 12 - 1}"


def ecart_cents(touche, intensite=1.0):
    """Écart en cents par rapport au tempérament égal.

    Aigus : la courbe monte doucement jusqu'au La5 (≈ +3 c), puis plus vite
    (≈ +14 c au La6, +34 c au La7, +41 c au Do8) : c'est ce qui fait chanter.
    Basses : descente modérée (≈ -4 c au La2, -18 c au La0).
    """
    octaves = (touche - INDEX_LA4) / 12
    if octaves >= 0:
        t = octaves
        c = 1.0 * t + 1.8 * t ** 2 + 0.55 * t ** 3
    else:
        b = -octaves
        c = -(0.5 * b + 0.4 * b ** 2 + 0.15 * b ** 3)
    return c * intensite


def frequence(touche, la, cents):
    egal = la * 2 ** ((touche - INDEX_LA4) / 12)
    return egal * 2 ** (cents / 1200)


def main():
    p = argparse.ArgumentParser(
        description="Courbe d'accord « chantant » pour PianoMeter.")
    p.add_argument("--la", type=float, default=440.0,
                   help="fréquence du La4 en Hz (défaut : 440)")
    p.add_argument("--intensite", type=float, default=1.0,
                   help="multiplie l'étirement (0.8 = plus sage, "
                        "1.2 = plus brillant ; défaut : 1.0)")
    p.add_argument("--csv", action="store_true", help="sortie CSV")
    args = p.parse_args()

    lignes = []
    for touche in range(1, 89):
        c = ecart_cents(touche, args.intensite)
        lignes.append((touche, nom_note(touche), round(c, 1),
                       round(frequence(touche, args.la, c), 2)))

    if args.csv:
        w = csv.writer(sys.stdout)
        w.writerow(["touche", "note", "ecart_cents", "frequence_hz"])
        w.writerows(lignes)
        return 0

    print(f"Style chantant — La4 = {args.la:g} Hz, "
          f"intensité {args.intensite:g}\n")
    print(f"{'Touche':>6}  {'Note':<6} {'Écart':>8}  {'Fréquence':>11}")
    for touche, note, c, f in lignes:
        print(f"{touche:>6}  {note:<6} {c:>+6.1f} c  {f:>8.2f} Hz")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
