import math

import numpy as np
import pytest

from pianotuner import dsp, temperaments
from pianotuner.curve import CurveParams, TuningCurve
from pianotuner.engine import Analyzer, RingBuffer
from pianotuner.inharmonicity import InharmonicityModel, fit_partials, measure_note, partial_freq
from pianotuner.notes import equal_freq, key_name, parse_key
from pianotuner.session import TuningFile
from pianotuner.synth import VirtualPiano, piano_tone

SR = 48000


def cents(a, b):
    return 1200 * math.log2(a / b)


# --- notes ---------------------------------------------------------------
def test_key_names_roundtrip():
    assert key_name(1) == "A0" and key_name(40) == "C4" and key_name(88) == "C8"
    assert key_name(49, "latin") == "La3"
    for k in range(1, 89):
        assert parse_key(key_name(k)) == k
        assert parse_key(key_name(k, "latin")) == k
    assert parse_key("Bb3") == parse_key("A#3")
    assert parse_key("49") == 49
    with pytest.raises(ValueError):
        parse_key("H9")


# --- DSP -------------------------------------------------------------------
@pytest.mark.parametrize("f", [41.2, 261.63, 440.0, 1975.5, 4186.0])
def test_peak_precision_hundredth_of_cent(f):
    t = np.arange(int(SR * 0.4)) / SR
    x = np.exp(-t / 0.8) * np.sin(2 * np.pi * f * t + 0.3)
    spec = dsp.Spectrum(x, SR)
    fr, _ = spec.peak(f * 0.99, f * 1.01)
    assert abs(cents(fr, f)) < 0.01
    fr2, _ = spec.peak(f * 0.99, f * 1.01, refine=False)
    assert abs(cents(fr2, f)) < 0.05


def test_find_partial_rejects_noise():
    x = np.random.default_rng(1).normal(0, 0.01, SR // 2)
    assert dsp.find_partial(dsp.Spectrum(x, SR), 440.0, 30) is None


def test_ring_buffer_wraps():
    rb = RingBuffer(100)
    rb.push(np.arange(70))
    rb.push(np.arange(70, 150))
    last, start = rb.last(50)
    assert start == 100 and np.array_equal(last, np.arange(100, 150))
    assert np.array_equal(rb.range(60, 80), np.arange(60, 80))
    assert rb.range(10, 20) is None


# --- inharmonicité -------------------------------------------------------
def test_fit_partials_exact():
    pts = [(n, partial_freq(110.0, 3e-4, n)) for n in range(1, 10)]
    f0, b, res = fit_partials(pts)
    assert abs(cents(f0, 110.0)) < 1e-6 and abs(b / 3e-4 - 1) < 1e-6 and res < 1e-6


@pytest.mark.parametrize("key", [3, 16, 28, 40, 52, 64, 76, 85])
def test_measure_note_recovers_b(key):
    model = InharmonicityModel()
    f0 = equal_freq(key) * 2 ** (17 / 1200)          # piano désaccordé de 17 c
    b = model.b(key) * 1.5                           # et plus inharmonique que le modèle
    x = piano_tone(f0, b, SR, 1.8, noise_db=-65, seed=key)
    m = measure_note(x[int(0.1 * SR):], SR, key)
    assert m is not None and len(m.partials) >= 2
    assert abs(cents(m.f0, f0)) < 0.1
    if len(m.partials) >= 3:
        assert abs(m.b / b - 1) < 0.03


def test_model_fits_measurements():
    meas = {16: 2.5e-4, 40: 4e-4, 64: 2.5e-3, 76: 7e-3}
    m = InharmonicityModel(meas)
    for k, b in meas.items():
        assert abs(math.log(m.b(k) / b)) < 0.35
    assert m.b(88) > m.b(64) > m.b(40)
    assert m.b(1) > m.b(20)


# --- courbe d'accord ----------------------------------------------------
def test_curve_shape_and_reference():
    c = TuningCurve()
    assert abs(c.fundamental(49) - 440.0) < 1e-9
    f = [c.fundamental(k) for k in range(1, 89)]
    assert all(b > a for a, b in zip(f, f[1:]))
    assert 10 < c.cents_from_equal(88) < 45          # aigus étirés vers le haut
    assert -50 < c.cents_from_equal(1) < -10         # graves vers le bas
    assert abs(c.cents_from_equal(40)) < 3


def test_mid_octave_is_4_2():
    c = TuningCurve(CurveParams(oct_mid=2.0))
    # octave 4:2 La2-La3 : partiel 4 de A3 = partiel 2 de A4
    assert abs(cents(c.partial_target(37, 4), c.partial_target(49, 2))) < 1e-6


def test_treble_top_octave_2_1():
    c = TuningCurve(CurveParams(oct_top=1.0, double_octave_treble=0.0))
    assert abs(cents(c.partial_target(76, 2), c.partial_target(88, 1))) < 1e-6


def test_more_inharmonicity_means_more_stretch():
    lo = TuningCurve(model=InharmonicityModel({40: 2e-4, 64: 1e-3}))
    hi = TuningCurve(model=InharmonicityModel({40: 8e-4, 64: 4e-3}))
    assert hi.cents_from_equal(88) > lo.cents_from_equal(88)
    assert hi.cents_from_equal(1) < lo.cents_from_equal(1)


def test_offsets_and_pitch():
    c = TuningCurve(CurveParams(a4=442.0, offsets={60: 3.0}))
    assert abs(c.fundamental(49) - 442.0) < 1e-9
    ref = TuningCurve(CurveParams(a4=442.0))
    assert abs(cents(c.fundamental(60), ref.fundamental(60)) - 3.0) < 1e-9
    assert abs(cents(c.fundamental(72), ref.fundamental(72))) < 1e-9   # non propagé


def test_temperaments():
    eq = temperaments.offsets("equal")
    assert eq == [0.0] * 12
    w = temperaments.offsets("werckmeister3")
    assert abs(w[9]) < 1e-9 and abs((w[0] - w[9]) - 11.73) < 0.05
    for name in temperaments.TEMPERAMENTS:
        o = temperaments.offsets(name)
        assert len(o) == 12 and abs(o[9]) < 1e-9
    c = TuningCurve(CurveParams(temperament="vallotti"))
    e = TuningCurve()
    assert abs(cents(c.fundamental(40), e.fundamental(40)) - 5.87) < 0.1   # Do +5,9 c


# --- moteur temps réel ---------------------------------------------------
def run(an, vp, seconds):
    out = []
    for _ in range(int(seconds / 0.05)):
        an.push(vp.read(int(SR * 0.05)))
        out.append(an.process())
    return out


@pytest.mark.parametrize("key,det", [(10, 6.0), (40, -7.5), (49, 3.0), (80, -2.0)])
def test_live_reading(key, det):
    an = Analyzer(SR)
    an.auto_switch = False
    vp = VirtualPiano(SR)
    an.set_key(key)
    vp.detune_cents = det
    vp.set_note(key, an.curve.fundamental(key), an.curve.B(key))
    rs = [r.cents for r in run(an, vp, 1.5)[10:] if r.cents is not None]
    assert rs and abs(np.median(rs) - (det + 0.125)) < 0.05   # +0,125 : unisson à 0,25 c


def test_auto_note_switching():
    an = Analyzer(SR)
    vp = VirtualPiano(SR)
    an.set_key(49)
    vp.set_note(51, an.curve.fundamental(51), an.curve.B(51))
    run(an, vp, 1.0)
    assert an.key == 51


def test_measurement_capture():
    an = Analyzer(SR)
    vp = VirtualPiano(SR)
    got = {}
    an.arm_measurement(30, lambda k, m: got.update(m=m))
    vp.set_note(30, an.curve.fundamental(30), 3e-4)
    an.set_key(30)
    run(an, vp, 6.0)
    assert got["m"] is not None and abs(got["m"].b / 3e-4 - 1) < 0.02


# --- fiche ---------------------------------------------------------------
def test_tuning_file_roundtrip(tmp_path):
    tf = TuningFile(name="Steinway D – salle 2", make="Steinway")
    tf.params.temperament = "kirnberger3"
    tf.params.offsets[88] = 2.0
    x = piano_tone(equal_freq(40), 4e-4, SR, 1.5)
    tf.add_measurement(measure_note(x[4800:], SR, 40))
    tf.pitch_raise.survey = {20: -30.0, 60: -20.0}
    tf.pitch_raise.enabled = True
    tf.results = {49: 0.1}
    p = tf.save(tmp_path / "p.ptune")
    t2 = TuningFile.load(p)
    assert t2.name == tf.name and t2.params.temperament == "kirnberger3"
    assert t2.params.offsets == {88: 2.0}
    assert abs(t2.measurements[40].b - tf.measurements[40].b) < 1e-12
    assert t2.results == {49: 0.1}
    assert abs(t2.curve().fundamental(30) - tf.curve().fundamental(30)) < 1e-9
    # surtension : interpolée entre notes relevées, opposée à l'écart
    assert t2.pitch_raise.overpull(40) > 0
    t2.export_csv(tmp_path / "t.csv")
    assert len((tmp_path / "t.csv").read_text(encoding="utf-8").splitlines()) == 89
