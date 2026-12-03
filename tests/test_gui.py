"""Test de fumée de l'interface (sans écran), avec le piano virtuel."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


def test_gui_measure_and_tune(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication

    from pianotuner.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])

    def wait(ms):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    w = MainWindow(demo=True)
    w.show()
    w.arm_measure(40)
    for _ in range(40):
        wait(250)
        if 40 in w.tf.measurements:
            break
    assert 40 in w.tf.measurements
    true_b = w.source.true_model.b(40)
    assert abs(w.tf.measurements[40].b / true_b - 1) < 0.05

    w.select_key(49)
    wait(1200)
    c = w.meter.cents
    assert c is not None
    w.turn_pin(-c)
    for _ in range(20):
        wait(250)
        if 49 in w.tf.results:
            break
    assert abs(w.tf.results[49]) <= w.tol_spin.value()

    w.tf.save(tmp_path / "x.ptune")
    w.dirty = False
    w.close()
    app.processEvents()
