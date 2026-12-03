"""Fiche d'accord d'un piano : mesures, réglages de courbe, historique.

Enregistrée en JSON (extension .ptune) dans ~/PianoTuner par défaut.
"""
from __future__ import annotations

import csv
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .curve import CurveParams, TuningCurve
from .inharmonicity import InharmonicityModel, NoteMeasurement
from .notes import NUM_KEYS, key_name

FORMAT_VERSION = 1
DEFAULT_DIR = Path.home() / "PianoTuner"

# Notes conseillées pour la mesure d'inharmonicité (au moins 3 ou 4)
RECOMMENDED_NOTES = [16, 28, 40, 52, 64, 76]   # C2 C3 C4 C5 C6 C7


@dataclass
class PitchRaise:
    """Montée (ou descente) de diapason avec surtension.

    On relève d'abord l'écart actuel de chaque note ; pendant l'accord la cible
    est décalée de `pourcentage × écart` dans le sens opposé, pour compenser la
    détente du cadre et des autres cordes à mesure que la tension augmente.
    """
    enabled: bool = False
    survey: dict = field(default_factory=dict)       # touche -> écart relevé (cents)
    pct_bass: float = 20.0
    pct_mid: float = 25.0
    pct_treble: float = 30.0
    max_overpull: float = 25.0                        # cents

    def pct(self, key: int) -> float:
        return float(np.interp(key, [1, 30, 52, 88],
                               [self.pct_bass, self.pct_mid, self.pct_mid, self.pct_treble]))

    def deviation(self, key: int) -> float | None:
        """Écart relevé, interpolé entre les notes relevées voisines."""
        if not self.survey:
            return None
        if key in self.survey:
            return float(self.survey[key])
        ks = sorted(self.survey)
        return float(np.interp(key, ks, [self.survey[k] for k in ks]))

    def overpull(self, key: int) -> float:
        if not self.enabled:
            return 0.0
        d = self.deviation(key)
        if d is None:
            return 0.0
        v = -d * self.pct(key) / 100.0
        return float(np.clip(v, -self.max_overpull, self.max_overpull))

    def to_dict(self):
        return {"enabled": self.enabled, "survey": {str(k): v for k, v in self.survey.items()},
                "pct_bass": self.pct_bass, "pct_mid": self.pct_mid, "pct_treble": self.pct_treble,
                "max_overpull": self.max_overpull}

    @classmethod
    def from_dict(cls, d):
        p = cls()
        for k in ("enabled", "pct_bass", "pct_mid", "pct_treble", "max_overpull"):
            if k in d:
                setattr(p, k, d[k])
        p.survey = {int(k): float(v) for k, v in d.get("survey", {}).items()}
        return p


@dataclass
class TuningFile:
    name: str = "Nouveau piano"
    make: str = ""
    model: str = ""
    serial: str = ""
    kind: str = "à queue"            # à queue / droit
    location: str = ""
    owner: str = ""
    notes: str = ""
    params: CurveParams = field(default_factory=CurveParams)
    measurements: dict = field(default_factory=dict)     # touche -> NoteMeasurement
    pitch_raise: PitchRaise = field(default_factory=PitchRaise)
    results: dict = field(default_factory=dict)          # touche -> écart final (cents)
    history: list = field(default_factory=list)          # [{date, a4, résumé}]
    created: str = field(default_factory=lambda: time.strftime("%Y-%m-%d %H:%M"))
    path: str | None = None

    # --- modèle et courbe ---------------------------------------------
    def model_(self) -> InharmonicityModel:
        return InharmonicityModel({k: m.b for k, m in self.measurements.items()},
                                  {k: max(0.05, m.quality) for k, m in self.measurements.items()})

    def curve(self) -> TuningCurve:
        return TuningCurve(self.params, self.model_())

    def add_measurement(self, m: NoteMeasurement):
        self.measurements[m.key] = m

    # --- sérialisation ------------------------------------------------
    def to_dict(self):
        return {"format": "pianotuner", "version": FORMAT_VERSION,
                "name": self.name, "make": self.make, "model": self.model, "serial": self.serial,
                "kind": self.kind, "location": self.location, "owner": self.owner, "notes": self.notes,
                "created": self.created, "params": self.params.to_dict(),
                "measurements": [m.to_dict() for m in sorted(self.measurements.values(), key=lambda m: m.key)],
                "pitch_raise": self.pitch_raise.to_dict(),
                "results": {str(k): v for k, v in self.results.items()},
                "history": self.history}

    @classmethod
    def from_dict(cls, d):
        if d.get("format") != "pianotuner":
            raise ValueError("ce fichier n'est pas une fiche d'accord")
        t = cls()
        for k in ("name", "make", "model", "serial", "kind", "location", "owner", "notes", "created"):
            if k in d:
                setattr(t, k, d[k])
        t.params = CurveParams.from_dict(d.get("params", {}))
        t.measurements = {m["key"]: NoteMeasurement.from_dict(m) for m in d.get("measurements", [])}
        t.pitch_raise = PitchRaise.from_dict(d.get("pitch_raise", {}))
        t.results = {int(k): float(v) for k, v in d.get("results", {}).items()}
        t.history = list(d.get("history", []))
        return t

    def save(self, path: str | Path | None = None):
        path = Path(path or self.path or DEFAULT_DIR / f"{safe_filename(self.name)}.ptune")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
        self.path = str(path)
        return path

    @classmethod
    def load(cls, path: str | Path):
        t = cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
        t.path = str(path)
        return t

    # --- rapports -----------------------------------------------------
    def export_csv(self, path: str | Path, notation: str = "anglo"):
        c = self.curve()
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["touche", "note", "f0_cible_Hz", "B", "ecart_ET_cents", "partiel",
                        "freq_partiel_Hz", "ecart_partiel_cents", "retouche_cents", "resultat_cents"])
            for r in c.table():
                k = r["key"]
                w.writerow([k, key_name(k, notation), f"{r['f0']:.4f}", f"{r['b']:.6f}", f"{r['cents']:.2f}",
                            r["partial"], f"{r['partial_freq']:.3f}", f"{r['partial_cents']:.2f}",
                            f"{self.params.offsets.get(k, 0.0):.1f}",
                            "" if k not in self.results else f"{self.results[k]:.2f}"])

    def summary(self) -> str:
        res = list(self.results.values())
        if not res:
            return "aucune note accordée"
        a = np.abs(res)
        return (f"{len(res)}/{NUM_KEYS} notes, écart moyen {a.mean():.2f} c, "
                f"max {a.max():.2f} c")


def safe_filename(name: str) -> str:
    keep = "".join(ch if ch.isalnum() or ch in " -_." else "_" for ch in name).strip()
    return keep or "piano"
