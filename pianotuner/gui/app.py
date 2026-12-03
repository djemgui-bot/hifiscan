"""Fenêtre principale de l'accordeur."""
from __future__ import annotations

import math
import sys
import time
from collections import deque
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
                               QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSplitter,
                               QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .. import __version__
from ..audio import MicSource, VirtualSource, audio_available, input_devices
from ..curve import CurveParams
from ..engine import Analyzer
from ..notes import NUM_KEYS, equal_freq, key_name
from ..session import DEFAULT_DIR, RECOMMENDED_NOTES, TuningFile
from ..temperaments import TEMPERAMENTS
from .widgets import (AMBER, BLUE, GREEN, CentsMeter, KeyboardWidget, LevelMeter, PlotWidget,
                      StrobeWidget, color_for_cents)

SR = 48000
CENTS_STYLE = "font-size: 60px; font-weight: bold;"
STATUS_STYLE = "font-size: 15px; font-weight: bold;"
PC_NAMES = ["Do", "Do#", "Ré", "Mib", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La", "Sib", "Si"]

STYLE = """
QWidget { background: #15181d; color: #d8dee9; font-size: 13px; }
QTabWidget::pane { border: 1px solid #2a313b; }
QTabBar::tab { background: #1e232a; padding: 7px 16px; border: 1px solid #2a313b; }
QTabBar::tab:selected { background: #2a313b; color: #ffffff; }
QPushButton { background: #2a313b; border: 1px solid #3a4250; padding: 5px 12px; border-radius: 4px; }
QPushButton:hover { background: #343c48; }
QPushButton:checked { background: #2f6db5; }
QGroupBox { border: 1px solid #2a313b; margin-top: 14px; padding-top: 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; color: #8fa1b3; }
QLineEdit, QComboBox, QDoubleSpinBox, QPlainTextEdit, QListWidget, QTableWidget {
  background: #1e232a; border: 1px solid #3a4250; padding: 3px; }
QHeaderView::section { background: #232933; border: none; padding: 4px; }
QMenuBar, QMenu { background: #1e232a; }
QMenu::item:selected, QMenuBar::item:selected { background: #2f6db5; }
"""

INTERVALS = [  # (nom, demi-tons, partiel grave, partiel aigu)
    ("Tierce majeure", 4, 5, 4), ("Quarte", 5, 4, 3), ("Quinte", 7, 3, 2),
    ("Sixte majeure", 9, 5, 3), ("Octave 2:1", 12, 2, 1), ("Octave 4:2", 12, 4, 2),
    ("Octave 6:3", 12, 6, 3), ("Dixième", 16, 5, 2), ("Douzième", 19, 3, 1),
    ("Double octave", 24, 4, 1),
]


def q_label(q: float) -> str:
    q0, q1 = math.floor(q), math.ceil(q)
    if q0 == q1:
        return f"{2 * q0}:{q0}"
    return f"{2 * q0}:{q0} → {2 * q1}:{q1} ({(q - q0) * 100:.0f} %)"


class MainWindow(QMainWindow):
    def __init__(self, path: str | None = None, demo: bool = False):
        super().__init__()
        self.settings = QSettings("PianoTuner", "PianoTuner")
        self.notation = self.settings.value("notation", "anglo")
        self.tf = TuningFile()
        self.dirty = False
        self.analyzer = Analyzer(SR, self.tf.curve())
        self.source = None
        self.readings = deque()           # (temps, cents) de la note courante
        self.validated_key = None
        self.survey_mode = False
        self.wizard = []                  # notes restant à mesurer (assistant)
        self._updating = False

        self.setWindowTitle("PianoTuner")
        self.resize(1180, 820)
        self._build_ui()
        self._build_menus()
        self._build_shortcuts()
        if path:
            self.open_file(path)
        else:
            self.refresh_all()
        self.start_audio(demo or not audio_available()[0], self.settings.value("device", None))

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.on_tick)
        self.timer.start(50)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 8)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._tab_tuning(), "Accord")
        self.tabs.addTab(self._tab_measure(), "Inharmonicité")
        self.tabs.addTab(self._tab_curve(), "Courbe d'accord")
        self.tabs.addTab(self._tab_pitch_raise(), "Montée de diapason")
        self.tabs.addTab(self._tab_piano(), "Fiche piano")
        root.addWidget(self.tabs, 1)
        self.keyboard = KeyboardWidget()
        self.keyboard.keyClicked.connect(self.select_key)
        root.addWidget(self.keyboard)
        self.setCentralWidget(central)

        sb = self.statusBar()
        self.level = LevelMeter()
        self.source_label = QLabel()
        self.file_label = QLabel()
        sb.addPermanentWidget(self.file_label)
        sb.addPermanentWidget(self.source_label)
        sb.addPermanentWidget(QLabel("Niveau"))
        sb.addPermanentWidget(self.level)

    def _tab_tuning(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        top = QHBoxLayout()
        self.note_label = QLabel("A4")
        self.note_label.setStyleSheet("font-size: 72px; font-weight: bold;")
        self.note_label.setMinimumWidth(260)
        top.addWidget(self.note_label)
        info = QVBoxLayout()
        self.info_label = QLabel()
        self.target_label = QLabel()
        self.freq_label = QLabel()
        self.extra_label = QLabel()
        for lb in (self.info_label, self.target_label, self.freq_label, self.extra_label):
            lb.setStyleSheet("font-size: 15px;")
            info.addWidget(lb)
        info.addStretch()
        top.addLayout(info, 1)
        self.cents_label = QLabel("—")
        self.cents_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.cents_label.setMinimumWidth(300)
        self.cents_label.setStyleSheet(CENTS_STYLE + "color: #7b8494;")
        top.addWidget(self.cents_label)
        lay.addLayout(top)

        self.strobe = StrobeWidget()
        lay.addWidget(self.strobe, 1)
        self.meter = CentsMeter()
        lay.addWidget(self.meter)

        ctl = QHBoxLayout()
        prev = QPushButton("◀ Note préc.")
        prev.clicked.connect(lambda: self.select_key(self.analyzer.key - 1))
        nxt = QPushButton("Note suiv. ▶")
        nxt.clicked.connect(lambda: self.select_key(self.analyzer.key + 1))
        ctl.addWidget(prev)
        ctl.addWidget(nxt)
        ctl.addSpacing(12)
        ctl.addWidget(QLabel("Partiel"))
        self.partial_combo = QComboBox()
        self.partial_combo.addItem("Auto", 0)
        for n in range(1, 13):
            self.partial_combo.addItem(str(n), n)
        self.partial_combo.currentIndexChanged.connect(self.on_partial_changed)
        ctl.addWidget(self.partial_combo)
        self.auto_cb = QCheckBox("Changement de note auto")
        self.auto_cb.setChecked(True)
        self.auto_cb.toggled.connect(lambda v: setattr(self.analyzer, "auto_switch", v))
        ctl.addWidget(self.auto_cb)
        self.validate_cb = QCheckBox("Valider les notes justes")
        self.validate_cb.setChecked(True)
        ctl.addWidget(self.validate_cb)
        ctl.addWidget(QLabel("Tolérance"))
        self.tol_spin = QDoubleSpinBox()
        self.tol_spin.setRange(0.1, 5.0)
        self.tol_spin.setSingleStep(0.1)
        self.tol_spin.setValue(float(self.settings.value("tolerance", 1.0)))
        self.tol_spin.setSuffix(" c")
        self.tol_spin.valueChanged.connect(self.on_tol_changed)
        ctl.addWidget(self.tol_spin)
        ctl.addStretch()
        self.mode_label = QLabel()
        ctl.addWidget(self.mode_label)
        lay.addLayout(ctl)

        self.demo_box = QWidget()
        dl = QHBoxLayout(self.demo_box)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(QLabel("Piano virtuel — tourner la cheville :"))
        for c in (-5, -1, -0.2, 0.2, 1, 5):
            b = QPushButton(f"{c:+g} c")
            b.clicked.connect(lambda _=False, c=c: self.turn_pin(c))
            dl.addWidget(b)
        dl.addStretch()
        lay.addWidget(self.demo_box)
        return w

    def _tab_measure(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        expl = QLabel("Mesurez l'inharmonicité de 3 à 6 notes réparties sur le clavier (conseillé : "
                      + ", ".join(key_name(k, self.notation) for k in RECOMMENDED_NOTES)
                      + "). Jouez chaque note fort et laissez-la sonner ; la courbe d'accord est "
                      "recalculée après chaque mesure.")
        expl.setWordWrap(True)
        lay.addWidget(expl)
        bl = QHBoxLayout()
        b1 = QPushButton("Mesurer la note courante")
        b1.clicked.connect(lambda: self.arm_measure(self.analyzer.key))
        b2 = QPushButton("Assistant : notes conseillées")
        b2.clicked.connect(self.start_wizard)
        b3 = QPushButton("Annuler")
        b3.clicked.connect(self.cancel_measure)
        b4 = QPushButton("Supprimer la mesure sélectionnée")
        b4.clicked.connect(self.delete_measurement)
        for b in (b1, b2, b3, b4):
            bl.addWidget(b)
        bl.addStretch()
        lay.addLayout(bl)
        self.measure_status = QLabel()
        lay.addWidget(self.measure_status)
        split = QSplitter(Qt.Vertical)
        self.meas_table = QTableWidget(0, 8)
        self.meas_table.setHorizontalHeaderLabels(["Note", "B", "f0 (Hz)", "Écart ET (c)", "Partiels",
                                                   "Résidu (c)", "Qualité", "Date"])
        self.meas_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.meas_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.meas_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        split.addWidget(self.meas_table)
        self.b_plot = PlotWidget("Inharmonicité B (échelle log)", "", log=True)
        self.b_plot.keyClicked.connect(self.select_key)
        split.addWidget(self.b_plot)
        lay.addWidget(split, 1)
        return w

    def _dspin(self, lo, hi, step, dec=2, suffix=""):
        s = QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setSingleStep(step)
        s.setDecimals(dec)
        s.setSuffix(suffix)
        s.valueChanged.connect(self.on_params_changed)
        return s

    def _tab_curve(self):
        w = QWidget()
        lay = QHBoxLayout(w)
        left = QVBoxLayout()
        g1 = QGroupBox("Diapason et tempérament")
        f1 = QFormLayout(g1)
        self.a4_spin = self._dspin(380, 480, 0.1, 2, " Hz")
        f1.addRow("La (A4)", self.a4_spin)
        self.temp_combo = QComboBox()
        for k, t in TEMPERAMENTS.items():
            self.temp_combo.addItem(t["label"], k)
        self.temp_combo.currentIndexChanged.connect(self.on_params_changed)
        f1.addRow("Tempérament", self.temp_combo)
        self.root_combo = QComboBox()
        for i, n in enumerate(PC_NAMES):
            self.root_combo.addItem(n, i)
        self.root_combo.currentIndexChanged.connect(self.on_params_changed)
        f1.addRow("Tonique", self.root_combo)
        left.addWidget(g1)

        g2 = QGroupBox("Types d'octave (étirement)")
        f2 = QFormLayout(g2)
        self.q_spins = {}
        self.q_labels = {}
        for attr, lbl in (("oct_low_bass", "Extrême grave (La0)"), ("oct_bass", "Grave (Mi2)"),
                          ("oct_mid", "Médium"), ("oct_treble", "Aigu (Do7)"), ("oct_top", "Extrême aigu (Do8)")):
            s = self._dspin(1, 5, 0.25)
            lab = QLabel()
            row = QHBoxLayout()
            row.addWidget(s)
            row.addWidget(lab, 1)
            f2.addRow(lbl, row)
            self.q_spins[attr], self.q_labels[attr] = s, lab
        left.addWidget(g2)

        g3 = QGroupBox("Intervalles complémentaires et étirement libre")
        f3 = QFormLayout(g3)
        self.dbl_tre = self._dspin(0, 1, 0.05)
        self.twelfth_tre = self._dspin(0, 1, 0.05)
        self.dbl_bass = self._dspin(0, 1, 0.05)
        self.stretch_tre = self._dspin(-15, 15, 0.5, 1, " c")
        self.stretch_bass = self._dspin(-15, 15, 0.5, 1, " c")
        f3.addRow("Doubles octaves 4:1 (aigu)", self.dbl_tre)
        f3.addRow("Douzièmes 3:1 (aigu)", self.twelfth_tre)
        f3.addRow("Doubles octaves (grave)", self.dbl_bass)
        f3.addRow("Étirement aigu (au Do8)", self.stretch_tre)
        f3.addRow("Étirement grave (au La0)", self.stretch_bass)
        left.addWidget(g3)

        g4 = QGroupBox("Retouche de la note courante")
        f4 = QHBoxLayout(g4)
        self.offset_spin = QDoubleSpinBox()
        self.offset_spin.setRange(-30, 30)
        self.offset_spin.setSingleStep(0.5)
        self.offset_spin.setSuffix(" c")
        self.offset_spin.valueChanged.connect(self.on_offset_changed)
        f4.addWidget(self.offset_spin)
        clr = QPushButton("Effacer toutes")
        clr.clicked.connect(self.clear_offsets)
        f4.addWidget(clr)
        left.addWidget(g4)
        rst = QPushButton("Réglages par défaut")
        rst.clicked.connect(self.reset_params)
        left.addWidget(rst)
        left.addStretch()
        lw = QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(420)
        lay.addWidget(lw)

        right = QVBoxLayout()
        self.curve_plot = PlotWidget("Courbe d'accord : écart au tempérament égal", "cents")
        self.curve_plot.keyClicked.connect(self.select_key)
        right.addWidget(self.curve_plot, 2)
        self.beats_title = QLabel()
        right.addWidget(self.beats_title)
        self.beats_table = QTableWidget(len(INTERVALS), 4)
        self.beats_table.setHorizontalHeaderLabels(["Intervalle", "Avec", "Partiels", "Battements / s"])
        self.beats_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.beats_table.verticalHeader().setVisible(False)
        self.beats_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        right.addWidget(self.beats_table, 1)
        lay.addLayout(right, 1)
        return w

    def _tab_pitch_raise(self):
        w = QWidget()
        lay = QHBoxLayout(w)
        left = QVBoxLayout()
        expl = QLabel("Pour un piano très éloigné du diapason : relevez d'abord l'écart de chaque note "
                      "(jouez-les dans l'ordre), puis accordez avec surtension. La cible est décalée "
                      "d'un pourcentage de l'écart relevé pour compenser la détente du cadre.")
        expl.setWordWrap(True)
        left.addWidget(expl)
        self.pr_enable = QCheckBox("Appliquer la surtension pendant l'accord")
        self.pr_enable.toggled.connect(self.on_pr_changed)
        left.addWidget(self.pr_enable)
        g = QGroupBox("Surtension (% de l'écart)")
        f = QFormLayout(g)
        self.pr_bass = QDoubleSpinBox()
        self.pr_mid = QDoubleSpinBox()
        self.pr_tre = QDoubleSpinBox()
        self.pr_max = QDoubleSpinBox()
        for s, lbl in ((self.pr_bass, "Grave"), (self.pr_mid, "Médium"), (self.pr_tre, "Aigu")):
            s.setRange(0, 100)
            s.setSuffix(" %")
            s.valueChanged.connect(self.on_pr_changed)
            f.addRow(lbl, s)
        self.pr_max.setRange(0, 100)
        self.pr_max.setSuffix(" c")
        self.pr_max.valueChanged.connect(self.on_pr_changed)
        f.addRow("Surtension maximale", self.pr_max)
        left.addWidget(g)
        self.survey_btn = QPushButton("Commencer le relevé")
        self.survey_btn.setCheckable(True)
        self.survey_btn.toggled.connect(self.toggle_survey)
        left.addWidget(self.survey_btn)
        clr = QPushButton("Effacer le relevé")
        clr.clicked.connect(self.clear_survey)
        left.addWidget(clr)
        self.pr_summary = QLabel()
        self.pr_summary.setWordWrap(True)
        left.addWidget(self.pr_summary)
        left.addStretch()
        lw = QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(380)
        lay.addWidget(lw)
        self.pr_plot = PlotWidget("Relevé et surtension", "cents")
        self.pr_plot.keyClicked.connect(self.select_key)
        lay.addWidget(self.pr_plot, 1)
        return w

    def _tab_piano(self):
        w = QWidget()
        lay = QHBoxLayout(w)
        g = QGroupBox("Piano")
        f = QFormLayout(g)
        self.piano_fields = {}
        for attr, lbl in (("name", "Nom de la fiche"), ("make", "Marque"), ("model", "Modèle"),
                          ("serial", "N° de série"), ("location", "Lieu"), ("owner", "Propriétaire")):
            e = QLineEdit()
            e.textEdited.connect(lambda txt, a=attr: self.on_piano_field(a, txt))
            f.addRow(lbl, e)
            self.piano_fields[attr] = e
        self.kind_combo = QComboBox()
        self.kind_combo.addItems(["à queue", "droit", "demi-queue", "crapaud", "console"])
        self.kind_combo.currentTextChanged.connect(lambda t: self.on_piano_field("kind", t))
        f.addRow("Type", self.kind_combo)
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.textChanged.connect(lambda: self.on_piano_field("notes", self.notes_edit.toPlainText()))
        f.addRow("Notes", self.notes_edit)
        lay.addWidget(g, 1)
        g2 = QGroupBox("Séances")
        v = QVBoxLayout(g2)
        self.result_label = QLabel()
        self.result_label.setWordWrap(True)
        v.addWidget(self.result_label)
        b = QPushButton("Clore la séance (archiver les résultats)")
        b.clicked.connect(self.close_session)
        v.addWidget(b)
        self.history_list = QListWidget()
        v.addWidget(self.history_list, 1)
        lay.addWidget(g2, 1)
        return w

    def _build_menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&Fichier")
        for text, key, slot in (("Nouvelle fiche", QKeySequence.New, self.new_file),
                                ("Ouvrir…", QKeySequence.Open, self.open_dialog),
                                ("Enregistrer", QKeySequence.Save, self.save),
                                ("Enregistrer sous…", QKeySequence.SaveAs, self.save_as),
                                ("Exporter la table (CSV)…", None, self.export_csv)):
            a = QAction(text, self)
            if key:
                a.setShortcut(key)
            a.triggered.connect(slot)
            m.addAction(a)
        m.addSeparator()
        q = QAction("Quitter", self)
        q.setShortcut(QKeySequence.Quit)
        q.triggered.connect(self.close)
        m.addAction(q)

        am = mb.addMenu("&Audio")
        self.audio_group = QActionGroup(self)
        ok, err = audio_available()
        devs = input_devices()
        if not ok:
            a = QAction(f"Micro indisponible ({err})", self)
            a.setEnabled(False)
            am.addAction(a)
        for idx, name in devs:
            a = QAction(name, self, checkable=True)
            a.triggered.connect(lambda _=False, i=idx: self.start_audio(False, i))
            self.audio_group.addAction(a)
            am.addAction(a)
        am.addSeparator()
        self.demo_action = QAction("Piano virtuel (démonstration)", self, checkable=True)
        self.demo_action.triggered.connect(lambda: self.start_audio(True))
        self.audio_group.addAction(self.demo_action)
        am.addAction(self.demo_action)

        vm = mb.addMenu("A&ffichage")
        g = QActionGroup(self)
        for val, text in (("anglo", "Notation internationale (A4)"), ("latin", "Notation française (La3)")):
            a = QAction(text, self, checkable=True)
            a.setChecked(self.notation == val)
            a.triggered.connect(lambda _=False, v=val: self.set_notation(v))
            g.addAction(a)
            vm.addAction(a)

        hm = mb.addMenu("&Aide")
        a = QAction("Raccourcis clavier", self)
        a.triggered.connect(self.show_shortcuts)
        hm.addAction(a)
        a = QAction("À propos", self)
        a.triggered.connect(lambda: QMessageBox.about(
            self, "PianoTuner", f"PianoTuner {__version__}\nAccordeur de piano professionnel : "
            "mesure d'inharmonicité, accord étiré calculé sur mesure, stroboscope, tempéraments "
            "historiques, montée de diapason."))
        hm.addAction(a)

    def _build_shortcuts(self):
        for seq, fn in (("Left", lambda: self.select_key(self.analyzer.key - 1)),
                        ("Right", lambda: self.select_key(self.analyzer.key + 1)),
                        ("PgDown", lambda: self.select_key(self.analyzer.key - 12)),
                        ("PgUp", lambda: self.select_key(self.analyzer.key + 12)),
                        ("Up", lambda: self.step_partial(1)),
                        ("Down", lambda: self.step_partial(-1)),
                        ("M", lambda: self.arm_measure(self.analyzer.key)),
                        ("A", lambda: self.auto_cb.toggle()),
                        ("Escape", self.cancel_measure)):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(fn)

    def show_shortcuts(self):
        QMessageBox.information(self, "Raccourcis", "← / →  note précédente / suivante\n"
                                "Pg↑ / Pg↓  octave\n↑ / ↓  partiel affiché\nM  mesurer la note courante\n"
                                "A  changement de note automatique\nÉchap  annuler la mesure")

    # -------------------------------------------------------------- audio
    def start_audio(self, demo: bool, device=None):
        if self.source:
            self.source.close()
            self.source = None
        if not demo:
            try:
                self.source = MicSource(self.analyzer.push, device=device, sr=SR)
                self.settings.setValue("device", device)
            except Exception as exc:
                QMessageBox.warning(self, "Audio", f"Impossible d'ouvrir le micro :\n{exc}\n\n"
                                    "Passage en mode piano virtuel.")
                demo = True
        if demo:
            self.source = VirtualSource(self.analyzer.push, SR)
            self.source.set_key(self.analyzer.key)
            self.demo_action.setChecked(True)
        self.demo_box.setVisible(demo)
        self.source_label.setText(f"Source : {self.source.name}")

    def turn_pin(self, cents):
        if isinstance(self.source, VirtualSource):
            self.source.turn_pin(cents)

    # ------------------------------------------------------------- boucle
    def on_tick(self):
        if self.source:
            self.source.poll()
        old_key = self.analyzer.key
        r = self.analyzer.process()
        self.level.set_level(r.level_db)
        if r.key != old_key:
            self.on_key_changed()
        self.strobe.set_bands(r.bands, r.signal)
        self.meter.set_cents(r.cents)
        if r.cents is not None:
            col = color_for_cents(r.cents, self.tol_spin.value())
            self.cents_label.setText(f"{r.cents:+.1f} c")
            self.cents_label.setStyleSheet(CENTS_STYLE + f"color: {col.name()};")
            self.freq_label.setText(f"Mesuré : {r.freq:.3f} Hz")
            self._track_stability(r)
        else:
            self.cents_label.setStyleSheet(CENTS_STYLE + "color: #7b8494;")
            if not r.signal:
                self.readings.clear()

    def _track_stability(self, r):
        now = r.time
        self.readings.append((now, r.cents))
        while self.readings and now - self.readings[0][0] > 1.2:
            self.readings.popleft()
        if len(self.readings) < 10 or now - self.readings[0][0] < 1.0:
            return
        vals = [c for _, c in self.readings]
        mean = sum(vals) / len(vals)
        spread = max(vals) - min(vals)
        key = r.key
        if self.survey_mode:
            if spread < 1.5 and key not in self.tf.pitch_raise.survey:
                # écart par rapport à la cible sans surtension
                self.tf.pitch_raise.survey[key] = round(mean, 2)
                self.mark_dirty()
                self.refresh_pitch_raise()
                self.keyboard.status[key] = mean
                self.keyboard.update()
                self.statusBar().showMessage(f"Relevé {key_name(key, self.notation)} : {mean:+.1f} c", 3000)
            return
        tol = self.tol_spin.value()
        if self.validate_cb.isChecked() and spread < 0.6 and abs(mean) <= tol and self.validated_key != key:
            self.validated_key = key
            self.tf.results[key] = round(mean, 2)
            self.keyboard.status[key] = mean
            self.keyboard.update()
            self.mark_dirty()
            self.statusBar().showMessage(f"{key_name(key, self.notation)} validée ({mean:+.2f} c)", 3000)
            self.refresh_results()

    # ---------------------------------------------------------- sélection
    def select_key(self, key: int):
        key = max(1, min(NUM_KEYS, int(key)))
        self.analyzer.set_key(key)
        self.analyzer.partial = None
        self.on_key_changed()

    def on_key_changed(self):
        key = self.analyzer.key
        self.readings.clear()
        if self.validated_key != key:
            self.validated_key = None
        if isinstance(self.source, VirtualSource):
            self.source.set_key(key)
        self._updating = True
        self.partial_combo.setCurrentIndex(self.analyzer.partial or 0)
        self.offset_spin.setValue(self.tf.params.offsets.get(key, 0.0))
        self._updating = False
        self.keyboard.current = key
        self.keyboard.update()
        self.curve_plot.cursor = key
        self.curve_plot.update()
        self.refresh_note_info()
        self.refresh_beats()

    def on_partial_changed(self):
        if self._updating:
            return
        self.analyzer.partial = self.partial_combo.currentData() or None
        self.refresh_note_info()

    def step_partial(self, d):
        n = max(1, min(12, self.analyzer.current_partial() + d))
        self.partial_combo.setCurrentIndex(n)

    def on_tol_changed(self, v):
        self.settings.setValue("tolerance", v)
        self.strobe.tol = self.meter.tol = self.keyboard.tol = v
        self.keyboard.update()

    def refresh_note_info(self):
        a = self.analyzer
        key, n = a.key, a.current_partial()
        c = a.curve
        self.note_label.setText(key_name(key, self.notation))
        self.info_label.setText(f"Touche {key} · partiel {n}"
                                + (" (auto)" if a.partial is None else "")
                                + f" · B = {c.B(key):.5f}")
        self.target_label.setText(f"Cible : {a.target():.3f} Hz "
                                  f"(fondamentale {c.fundamental(key):.3f} Hz, "
                                  f"{c.cents_from_equal(key):+.1f} c / égal)")
        extra = a.extra_cents.get(key, 0.0)
        parts = []
        if extra:
            parts.append(f"surtension {extra:+.1f} c")
        off = self.tf.params.offsets.get(key)
        if off:
            parts.append(f"retouche {off:+.1f} c")
        if key in self.tf.results:
            parts.append(f"validée {self.tf.results[key]:+.2f} c")
        self.extra_label.setText(" · ".join(parts))
        self.freq_label.setText("Mesuré : —")
        self.cents_label.setText("—")
        modes = []
        if self.survey_mode:
            modes.append("RELEVÉ")
        elif self.tf.pitch_raise.enabled:
            modes.append("SURTENSION")
        if a.measuring:
            modes.append(f"MESURE {key_name(a._measure_key, self.notation)}")
        self.mode_label.setText("  ".join(modes))
        self.mode_label.setStyleSheet("color: #ffb84d; font-weight: bold")

    # --------------------------------------------------------- mesures
    def arm_measure(self, key: int):
        if key != self.analyzer.key:
            self.select_key(key)
        self.analyzer.arm_measurement(key, self.on_measured)
        self.measure_status.setText(f"Jouez {key_name(key, self.notation)} fort et laissez sonner…")
        self.measure_status.setStyleSheet(STATUS_STYLE + "color: #ffb84d;")
        self.refresh_note_info()

    def start_wizard(self):
        self.wizard = list(RECOMMENDED_NOTES)
        self.arm_measure(self.wizard.pop(0))

    def cancel_measure(self):
        self.wizard = []
        self.analyzer.cancel_measurement()
        self.measure_status.setText("Mesure annulée.")
        self.measure_status.setStyleSheet(STATUS_STYLE)
        self.refresh_note_info()

    def on_measured(self, key, m):
        name = key_name(key, self.notation)
        if m is None or len(m.partials) < 2:
            self.measure_status.setText(f"{name} : mesure impossible (signal trop faible ou bruité). Rejouez la note.")
            self.measure_status.setStyleSheet(STATUS_STYLE + "color: #ff5c5c;")
            self.analyzer.arm_measurement(key, self.on_measured)
            return
        self.tf.add_measurement(m)
        self.mark_dirty()
        self.measure_status.setText(f"{name} : B = {m.b:.5f}, {len(m.partials)} partiels, "
                                    f"qualité {m.quality:.2f}")
        self.measure_status.setStyleSheet(STATUS_STYLE + "color: #3ddc84;")
        self.recompute()
        if self.wizard:
            nxt = self.wizard.pop(0)
            self.arm_measure(nxt)
            self.measure_status.setText(self.measure_status.text() + f" — maintenant {key_name(nxt, self.notation)}")

    def delete_measurement(self):
        rows = {i.row() for i in self.meas_table.selectedIndexes()}
        keys = sorted(self.tf.measurements)
        for r in rows:
            if r < len(keys):
                self.tf.measurements.pop(keys[r], None)
        if rows:
            self.mark_dirty()
            self.recompute()

    # ---------------------------------------------------------- courbe
    def on_params_changed(self, *_):
        if self._updating:
            return
        p = self.tf.params
        p.a4 = self.a4_spin.value()
        p.temperament = self.temp_combo.currentData()
        p.temperament_root = self.root_combo.currentData()
        for attr, s in self.q_spins.items():
            setattr(p, attr, s.value())
        p.double_octave_treble = self.dbl_tre.value()
        p.twelfth_treble = self.twelfth_tre.value()
        p.double_octave_bass = self.dbl_bass.value()
        p.stretch_treble = self.stretch_tre.value()
        p.stretch_bass = self.stretch_bass.value()
        self.mark_dirty()
        self.recompute()

    def on_offset_changed(self, v):
        if self._updating:
            return
        key = self.analyzer.key
        if abs(v) < 1e-9:
            self.tf.params.offsets.pop(key, None)
        else:
            self.tf.params.offsets[key] = v
        self.mark_dirty()
        self.recompute()

    def clear_offsets(self):
        self.tf.params.offsets.clear()
        self.mark_dirty()
        self.recompute()

    def reset_params(self):
        offs = self.tf.params.offsets
        a4 = self.tf.params.a4
        self.tf.params = CurveParams(a4=a4, offsets=offs)
        self.mark_dirty()
        self.refresh_all()

    def recompute(self):
        self.analyzer.set_curve(self.tf.curve())
        self.apply_pitch_raise()
        self.refresh_all(params=False)

    # ---------------------------------------------- montée de diapason
    def apply_pitch_raise(self):
        pr = self.tf.pitch_raise
        if self.survey_mode or not pr.enabled:
            self.analyzer.extra_cents = {}
        else:
            self.analyzer.extra_cents = {k: pr.overpull(k) for k in range(1, NUM_KEYS + 1)}

    def on_pr_changed(self, *_):
        if self._updating:
            return
        pr = self.tf.pitch_raise
        pr.enabled = self.pr_enable.isChecked()
        pr.pct_bass, pr.pct_mid, pr.pct_treble = self.pr_bass.value(), self.pr_mid.value(), self.pr_tre.value()
        pr.max_overpull = self.pr_max.value()
        self.mark_dirty()
        self.apply_pitch_raise()
        self.refresh_pitch_raise()
        self.refresh_note_info()

    def toggle_survey(self, on):
        self.survey_mode = on
        self.survey_btn.setText("Terminer le relevé" if on else "Commencer le relevé")
        self.keyboard.status = dict(self.tf.pitch_raise.survey) if on else dict(self.tf.results)
        self.keyboard.update()
        self.apply_pitch_raise()
        if on:
            self.tabs.setCurrentIndex(0)
            self.auto_cb.setChecked(True)
            self.analyzer.search_cents = 100.0
        else:
            self.analyzer.search_cents = 60.0
        self.refresh_note_info()

    def clear_survey(self):
        self.tf.pitch_raise.survey.clear()
        self.mark_dirty()
        self.apply_pitch_raise()
        self.refresh_pitch_raise()

    # --------------------------------------------------- fiche / séance
    def on_piano_field(self, attr, value):
        if self._updating:
            return
        setattr(self.tf, attr, value)
        self.mark_dirty()

    def close_session(self):
        if not self.tf.results:
            QMessageBox.information(self, "Séance", "Aucune note validée dans cette séance.")
            return
        self.tf.history.append({"date": time.strftime("%Y-%m-%d %H:%M"), "a4": self.tf.params.a4,
                                "temperament": self.tf.params.temperament,
                                "summary": self.tf.summary(),
                                "results": {str(k): v for k, v in self.tf.results.items()}})
        self.tf.results = {}
        self.keyboard.status = {}
        self.mark_dirty()
        self.refresh_results()

    # ------------------------------------------------------- rafraîchir
    def refresh_all(self, params: bool = True):
        if params:
            self.load_params_into_ui()
        self.analyzer.set_curve(self.tf.curve()) if params else None
        self.apply_pitch_raise()
        self.keyboard.status = dict(self.tf.pitch_raise.survey) if self.survey_mode else dict(self.tf.results)
        self.keyboard.marks = set(self.tf.measurements)
        self.keyboard.notation = self.notation
        self.keyboard.update()
        self.refresh_measurements()
        self.refresh_curve()
        self.refresh_pitch_raise()
        self.refresh_results()
        self.on_key_changed()
        self.update_title()

    def load_params_into_ui(self):
        self._updating = True
        p = self.tf.params
        self.a4_spin.setValue(p.a4)
        self.temp_combo.setCurrentIndex(max(0, self.temp_combo.findData(p.temperament)))
        self.root_combo.setCurrentIndex(p.temperament_root)
        for attr, s in self.q_spins.items():
            s.setValue(getattr(p, attr))
        self.dbl_tre.setValue(p.double_octave_treble)
        self.twelfth_tre.setValue(p.twelfth_treble)
        self.dbl_bass.setValue(p.double_octave_bass)
        self.stretch_tre.setValue(p.stretch_treble)
        self.stretch_bass.setValue(p.stretch_bass)
        pr = self.tf.pitch_raise
        self.pr_enable.setChecked(pr.enabled)
        self.pr_bass.setValue(pr.pct_bass)
        self.pr_mid.setValue(pr.pct_mid)
        self.pr_tre.setValue(pr.pct_treble)
        self.pr_max.setValue(pr.max_overpull)
        for attr, e in self.piano_fields.items():
            e.setText(getattr(self.tf, attr))
        self.kind_combo.setCurrentText(self.tf.kind)
        self.notes_edit.setPlainText(self.tf.notes)
        self._updating = False

    def refresh_measurements(self):
        c = self.analyzer.curve
        keys = sorted(self.tf.measurements)
        self.meas_table.setRowCount(len(keys))
        for row, k in enumerate(keys):
            m = self.tf.measurements[k]
            vals = [key_name(k, self.notation), f"{m.b:.6f}", f"{m.f0:.3f}",
                    f"{1200 * math.log2(m.f0 / equal_freq(k, c.params.a4)):+.1f}",
                    str(len(m.partials)), f"{m.residual_cents:.2f}", f"{m.quality:.2f}", m.date]
            for col, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if col == 6:
                    it.setForeground(GREEN if m.quality > 0.6 else AMBER)
                self.meas_table.setItem(row, col, it)
        model = c.b
        self.b_plot.notation = self.notation
        self.b_plot.set_series([
            (list(range(1, NUM_KEYS + 1)), list(model), BLUE, "line", "modèle"),
            (keys, [self.tf.measurements[k].b for k in keys], QColor("#c040ff"), "points", "mesures"),
        ])

    def refresh_curve(self):
        c = self.analyzer.curve
        for attr, lab in self.q_labels.items():
            lab.setText(q_label(getattr(self.tf.params, attr)))
        ks = list(range(1, NUM_KEYS + 1))
        self.curve_plot.notation = self.notation
        self.curve_plot.cursor = self.analyzer.key
        self.curve_plot.set_series([
            (ks, [c.cents_from_equal(k) for k in ks], BLUE, "line", "fondamentale"),
            (ks, [c.partial_cents_from_equal(k) for k in ks], AMBER, "line", "partiel accordé"),
            (sorted(self.tf.params.offsets), [c.cents_from_equal(k) for k in sorted(self.tf.params.offsets)],
             QColor("#ff5c5c"), "points", "retouches"),
        ])
        self.refresh_beats()

    def refresh_beats(self):
        c = self.analyzer.curve
        k = self.analyzer.key
        self.beats_title.setText(f"Battements calculés depuis {key_name(k, self.notation)} "
                                 "(vérification à l'oreille ; + = intervalle large)")
        for row, (name, st, pl, pu) in enumerate(INTERVALS):
            up = k + st
            if up > NUM_KEYS:
                vals = [name, "—", f"{pl}:{pu}", "—"]
            else:
                d = c.partial_target(up, pu) - c.partial_target(k, pl)
                vals = [name, key_name(up, self.notation), f"{pl}:{pu}", f"{d:+.2f}"]
            for col, v in enumerate(vals):
                self.beats_table.setItem(row, col, QTableWidgetItem(v))

    def refresh_pitch_raise(self):
        pr = self.tf.pitch_raise
        ks = sorted(pr.survey)
        n = len(ks)
        if n:
            mean = sum(pr.survey.values()) / n
            self.pr_summary.setText(f"{n} notes relevées, écart moyen {mean:+.1f} c "
                                    f"(min {min(pr.survey.values()):+.1f}, max {max(pr.survey.values()):+.1f}).")
        else:
            self.pr_summary.setText("Aucun relevé.")
        allk = list(range(1, NUM_KEYS + 1))
        was = pr.enabled
        pr.enabled = True
        over = [pr.overpull(k) if n else None for k in allk]
        pr.enabled = was
        self.pr_plot.notation = self.notation
        self.pr_plot.set_series([
            (ks, [pr.survey[k] for k in ks], QColor("#ff5c5c"), "points", "écart relevé"),
            (allk, over, GREEN, "line", "surtension appliquée"),
        ])

    def refresh_results(self):
        self.result_label.setText(f"Séance en cours : {self.tf.summary()}")
        self.history_list.clear()
        for h in reversed(self.tf.history):
            self.history_list.addItem(f"{h['date']} — La {h['a4']} Hz — {h.get('temperament', '')} — {h['summary']}")

    def set_notation(self, v):
        self.notation = v
        self.settings.setValue("notation", v)
        self.refresh_all(params=False)

    # ------------------------------------------------------- fichiers
    def mark_dirty(self):
        self.dirty = True
        self.update_title()

    def update_title(self):
        name = self.tf.name or "Sans nom"
        self.setWindowTitle(f"PianoTuner — {name}{' *' if self.dirty else ''}")
        self.file_label.setText(Path(self.tf.path).name if self.tf.path else "non enregistré")

    def confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        r = QMessageBox.question(self, "Fiche modifiée", "Enregistrer les modifications ?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def new_file(self):
        if not self.confirm_discard():
            return
        self.tf = TuningFile()
        self.dirty = False
        self.refresh_all()

    def open_dialog(self):
        if not self.confirm_discard():
            return
        DEFAULT_DIR.mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getOpenFileName(self, "Ouvrir une fiche", str(DEFAULT_DIR),
                                              "Fiches d'accord (*.ptune);;Tous (*)")
        if path:
            self.open_file(path)

    def open_file(self, path):
        try:
            self.tf = TuningFile.load(path)
        except Exception as exc:
            QMessageBox.critical(self, "Ouvrir", f"Lecture impossible :\n{exc}")
            return
        self.dirty = False
        self.refresh_all()

    def save(self) -> bool:
        if not self.tf.path:
            return self.save_as()
        self.tf.save()
        self.dirty = False
        self.update_title()
        self.statusBar().showMessage(f"Enregistré : {self.tf.path}", 3000)
        return True

    def save_as(self) -> bool:
        from ..session import safe_filename
        DEFAULT_DIR.mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(self, "Enregistrer la fiche",
                                              str(DEFAULT_DIR / f"{safe_filename(self.tf.name)}.ptune"),
                                              "Fiches d'accord (*.ptune)")
        if not path:
            return False
        if not path.endswith(".ptune"):
            path += ".ptune"
        self.tf.path = path
        return self.save()

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exporter la table", str(Path.home() / "accord.csv"),
                                              "CSV (*.csv)")
        if path:
            self.tf.export_csv(path, self.notation)

    def closeEvent(self, ev):
        if not self.confirm_discard():
            ev.ignore()
            return
        if self.source:
            self.source.close()
        ev.accept()


def main(path: str | None = None, demo: bool = False) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("PianoTuner")
    app.setStyleSheet(STYLE)
    w = MainWindow(path, demo)
    w.show()
    return app.exec()
