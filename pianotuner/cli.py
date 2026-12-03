"""Interface en ligne de commande."""
from __future__ import annotations

import argparse
import sys

from . import __version__
from .curve import CurveParams, TuningCurve
from .engine import analyze_file
from .inharmonicity import InharmonicityModel
from .notes import key_name, parse_key
from .session import TuningFile
from .temperaments import TEMPERAMENTS


def _curve_from_args(args) -> tuple[TuningCurve, TuningFile | None]:
    tf = TuningFile.load(args.tuning) if getattr(args, "tuning", None) else None
    params = tf.params if tf else CurveParams()
    if getattr(args, "a4", None):
        params.a4 = args.a4
    if getattr(args, "temperament", None):
        params.temperament = args.temperament
    meas = {k: m.b for k, m in tf.measurements.items()} if tf else {}
    for spec in getattr(args, "b", None) or []:
        note, val = spec.split("=")
        meas[parse_key(note)] = float(val)
    return TuningCurve(params, InharmonicityModel(meas)), tf


def cmd_gui(args):
    from .gui.app import main as gui_main
    return gui_main(args.file, demo=args.demo)


def cmd_analyze(args):
    from .wavio import read_wav
    x, sr = read_wav(args.wav)
    key = parse_key(args.key)
    curve, _ = _curve_from_args(args)
    m = analyze_file(x, sr, key, curve)
    if m is None:
        print("Aucun partiel exploitable trouvé.")
        return 1
    print(f"{key_name(key, args.notation)} (touche {key})")
    print(f"  f0 = {m.f0:.4f} Hz   B = {m.b:.6f}   résidu = {m.residual_cents:.3f} c   qualité = {m.quality}")
    print(f"  écart à la cible : {1200 * __import__('math').log2(m.f0 / curve.fundamental(key)):+.2f} c")
    print("  partiel   fréquence (Hz)   niveau (dB)")
    for n, f, db in m.partials:
        print(f"  {n:7d}   {f:14.4f}   {db:10.1f}")
    return 0


def cmd_curve(args):
    curve, _ = _curve_from_args(args)
    if args.csv:
        tf = TuningFile.load(args.tuning) if args.tuning else TuningFile()
        tf.params = curve.params
        tf.export_csv(args.csv, args.notation)
        print(f"Table écrite dans {args.csv}")
        return 0
    print(f"Diapason La = {curve.params.a4} Hz, tempérament : "
          f"{TEMPERAMENTS[curve.params.temperament]['label']}")
    print(" touche note     f0 (Hz)        B     écart ET   partiel  écart partiel")
    for r in curve.table():
        print(f" {r['key']:6d} {key_name(r['key'], args.notation):5s} {r['f0']:10.3f} {r['b']:9.6f}"
              f"  {r['cents']:+8.2f} c   {r['partial']:5d}   {r['partial_cents']:+8.2f} c")
    return 0


def cmd_temperaments(args):
    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    print(f"{'nom':15s}" + "".join(f"{n:>6s}" for n in names))
    for k, t in TEMPERAMENTS.items():
        print(f"{k:15s}" + "".join(f"{v:6.1f}" for v in t["offsets"]) + f"   {t['label']}")
    return 0


def cmd_synth(args):
    from .synth import piano_tone
    from .wavio import write_wav
    key = parse_key(args.key)
    curve, _ = _curve_from_args(args)
    f0 = curve.fundamental(key) * 2 ** (args.detune / 1200)
    b = args.inharmonicity or curve.B(key)
    x = piano_tone(f0, b, args.sr, args.duration, unison_cents=(0.0, args.unison))
    write_wav(args.out, x, args.sr)
    print(f"{args.out} : {key_name(key)} f0={f0:.3f} Hz B={b:.6f}")
    return 0


def cmd_devices(args):
    try:
        import sounddevice as sd
    except Exception as exc:  # PortAudio absent
        print(f"Audio indisponible : {exc}")
        return 1
    print(sd.query_devices())
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="pianotuner", description="Accordeur de piano professionnel")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--notation", choices=["anglo", "latin"], default="anglo")
    sub = p.add_subparsers(dest="cmd")

    g = sub.add_parser("gui", help="interface graphique (par défaut)")
    g.add_argument("file", nargs="?", help="fiche d'accord .ptune")
    g.add_argument("--demo", action="store_true", help="piano virtuel au lieu du micro")
    g.set_defaults(func=cmd_gui)

    def curve_opts(sp):
        sp.add_argument("--tuning", help="fiche d'accord .ptune")
        sp.add_argument("--a4", type=float, help="diapason (Hz)")
        sp.add_argument("--temperament", choices=list(TEMPERAMENTS))
        sp.add_argument("--b", action="append", metavar="NOTE=B",
                        help="inharmonicité mesurée, ex. --b C4=0.00038 (répétable)")

    a = sub.add_parser("analyze", help="mesurer une note enregistrée (WAV)")
    a.add_argument("wav")
    a.add_argument("--key", required=True, help="note jouée, ex. A4 ou La3")
    curve_opts(a)
    a.set_defaults(func=cmd_analyze)

    c = sub.add_parser("curve", help="afficher/exporter la courbe d'accord")
    curve_opts(c)
    c.add_argument("--csv", help="écrire la table en CSV")
    c.set_defaults(func=cmd_curve)

    t = sub.add_parser("temperaments", help="lister les tempéraments")
    t.set_defaults(func=cmd_temperaments)

    s = sub.add_parser("synth", help="générer une note de test (WAV)")
    s.add_argument("out")
    s.add_argument("--key", default="A4")
    s.add_argument("--detune", type=float, default=0.0, help="désaccord en cents")
    s.add_argument("--inharmonicity", type=float)
    s.add_argument("--unison", type=float, default=0.0, help="écart de la 2e corde (cents)")
    s.add_argument("--duration", type=float, default=3.0)
    s.add_argument("--sr", type=int, default=48000)
    curve_opts(s)
    s.set_defaults(func=cmd_synth)

    d = sub.add_parser("devices", help="lister les entrées audio")
    d.set_defaults(func=cmd_devices)
    return p


def main(argv=None):
    p = build_parser()
    args = p.parse_args(argv)
    if not args.cmd:
        args = p.parse_args(["gui"] + (argv if argv is not None else sys.argv[1:]))
    return args.func(args) or 0
