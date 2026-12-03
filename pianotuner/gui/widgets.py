"""Widgets dessinés : stroboscope, cents-mètre, clavier, graphiques, vumètre."""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..notes import NUM_KEYS, is_black, key_name, pitch_class

BG = QColor("#15181d")
PANEL = QColor("#1e232a")
GRID = QColor("#323944")
TEXT = QColor("#d8dee9")
DIM = QColor("#7b8494")
GREEN = QColor("#3ddc84")
AMBER = QColor("#ffb84d")
RED = QColor("#ff5c5c")
BLUE = QColor("#5cb3ff")


def color_for_cents(c: float | None, tol: float = 1.0) -> QColor:
    if c is None:
        return DIM
    a = abs(c)
    if a <= tol:
        return GREEN
    if a <= 5 * tol:
        return AMBER
    return RED


class StrobeWidget(QWidget):
    """Stroboscope à bandes : chaque bande correspond à un partiel et défile à la
    vitesse de l'écart de fréquence ; immobile = juste."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.bands = []          # [{'partial', 'pos', 'vel', 'amp', 'cents'}]
        self.tol = 1.0
        self._last = time.monotonic()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)

    def set_bands(self, bands, signal: bool):
        """bands : liste d'objets engine.Band."""
        new = []
        for i, b in enumerate(bands):
            old = self.bands[i] if i < len(self.bands) and self.bands[i]["partial"] == b.partial else None
            pos = old["pos"] if old else b.phase
            if b.cents is not None and signal:
                vel = max(-6.0, min(6.0, b.dfreq))      # cycles/s affichés
                # boucle à verrouillage de phase douce vers la phase mesurée
                err = ((b.phase - pos + 0.5) % 1.0) - 0.5
                if abs(b.dfreq) < 2.0:
                    pos += 0.25 * err
                amp = 1.0
            else:
                vel = old["vel"] * 0.5 if old else 0.0
                amp = (old["amp"] * 0.8) if old else 0.0
            new.append({"partial": b.partial, "pos": pos, "vel": vel, "amp": amp,
                        "cents": b.cents if signal else None})
        if not signal:
            for d in self.bands:
                d["amp"] *= 0.85
                d["cents"] = None
            if not bands:
                new = self.bands
        self.bands = new

    def _tick(self):
        now = time.monotonic()
        dt, self._last = now - self._last, now
        for b in self.bands:
            b["pos"] = (b["pos"] + b["vel"] * dt) % 1.0
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()
        p.fillRect(r, BG)
        if not self.bands:
            p.setPen(DIM)
            p.drawText(r, Qt.AlignCenter, "Jouez la note…")
            return
        n = len(self.bands)
        gap = 6
        bh = (r.height() - gap * (n + 1)) / n
        for i, b in enumerate(self.bands):
            y = gap + i * (bh + gap)
            band = QRectF(48, y, r.width() - 56, bh)
            p.fillRect(band, PANEL)
            col = QColor(color_for_cents(b["cents"], self.tol))
            col.setAlphaF(0.25 + 0.75 * max(0.0, min(1.0, b["amp"])))
            segs = 8 * (i + 1)       # plus de segments pour les partiels élevés
            w = band.width() / segs
            off = b["pos"] * w * 2
            p.save()
            p.setClipRect(band)
            x = band.left() - 2 * w + (off % (2 * w))
            while x < band.right():
                p.fillRect(QRectF(x, y, w, bh), col)
                x += 2 * w
            p.restore()
            p.setPen(DIM)
            p.drawText(QRectF(0, y, 44, bh), Qt.AlignVCenter | Qt.AlignRight, f"×{b['partial']}")


class CentsMeter(QWidget):
    """Aiguille horizontale ±range cents avec zone de tolérance."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(70)
        self.cents = None
        self.shown = 0.0
        self.range = 50.0
        self.tol = 1.0

    def set_cents(self, c):
        self.cents = c
        if c is not None:
            self.shown += 0.5 * (c - self.shown)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(10, 6, -10, -6)
        p.fillRect(self.rect(), BG)
        # échelle non linéaire : précise près de zéro
        def xpos(c):
            c = max(-self.range, min(self.range, c))
            s = math.copysign(math.sqrt(abs(c) / self.range), c)
            return r.center().x() + s * r.width() / 2
        p.setPen(QPen(GRID, 1))
        p.drawLine(r.left(), r.bottom() - 18, r.right(), r.bottom() - 18)
        tolr = QRectF(QPointF(xpos(-self.tol), r.top()), QPointF(xpos(self.tol), r.bottom() - 18))
        p.fillRect(tolr, QColor(61, 220, 132, 50))
        p.setFont(QFont(self.font().family(), 8))
        for c in (-50, -20, -10, -5, -2, 0, 2, 5, 10, 20, 50):
            if abs(c) > self.range:
                continue
            x = xpos(c)
            p.setPen(QPen(TEXT if c == 0 else GRID, 1))
            p.drawLine(QPointF(x, r.bottom() - 24), QPointF(x, r.bottom() - 18))
            p.setPen(DIM)
            p.drawText(QRectF(x - 20, r.bottom() - 16, 40, 16), Qt.AlignCenter, f"{c:+d}" if c else "0")
        if self.cents is not None:
            x = xpos(self.shown)
            col = color_for_cents(self.cents, self.tol)
            p.setPen(QPen(col, 4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(x, r.top() + 2), QPointF(x, r.bottom() - 20))


class KeyboardWidget(QWidget):
    """Clavier de 88 touches ; la couleur indique l'état de chaque note."""
    keyClicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(70)
        self.setMaximumHeight(110)
        self.current = 49
        self.status = {}        # touche -> cents (résultat) ou None
        self.marks = set()      # touches mesurées
        self.tol = 1.0
        self.notation = "anglo"

    def _white_keys(self):
        return [k for k in range(1, NUM_KEYS + 1) if not is_black(k)]

    def _geometry(self):
        whites = self._white_keys()
        ww = self.width() / len(whites)
        rects = {}
        for i, k in enumerate(whites):
            rects[k] = QRectF(i * ww, 0, ww, self.height())
        for k in range(1, NUM_KEYS + 1):
            if is_black(k):
                left = rects[k - 1]
                rects[k] = QRectF(left.right() - ww * 0.32, 0, ww * 0.64, self.height() * 0.62)
        return rects

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rects = self._geometry()
        for black in (False, True):
            for k, rc in rects.items():
                if is_black(k) != black:
                    continue
                base = QColor("#202020") if black else QColor("#f2f2f2")
                if k in self.status:
                    c = color_for_cents(self.status[k], self.tol)
                    base = c.darker(140) if black else c.lighter(130)
                if k == self.current:
                    base = BLUE
                p.setPen(QPen(QColor("#555"), 1))
                p.setBrush(base)
                p.drawRect(rc.adjusted(0.5, 0, -0.5, -0.5))
                if k in self.marks:
                    p.setBrush(QColor("#c040ff"))
                    p.setPen(Qt.NoPen)
                    d = min(rc.width() * 0.5, 7)
                    p.drawEllipse(QPointF(rc.center().x(), rc.bottom() - d - 3), d / 2, d / 2)
                if not black and pitch_class(k) == 0:
                    p.setPen(QColor("#666"))
                    f = p.font()
                    f.setPointSize(7)
                    p.setFont(f)
                    p.drawText(rc.adjusted(0, 0, 0, -12), Qt.AlignHCenter | Qt.AlignBottom,
                               key_name(k, self.notation))

    def mousePressEvent(self, ev):
        rects = self._geometry()
        pos = ev.position()
        for k, rc in rects.items():       # touches noires d'abord
            if is_black(k) and rc.contains(pos):
                self.keyClicked.emit(k)
                return
        for k, rc in rects.items():
            if not is_black(k) and rc.contains(pos):
                self.keyClicked.emit(k)
                return


class PlotWidget(QWidget):
    """Graphique simple : séries de points ou courbes en fonction de la touche."""
    keyClicked = Signal(int)

    def __init__(self, title="", ylabel="", log=False, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(180)
        self.title, self.ylabel, self.log = title, ylabel, log
        self.series = []    # (xs, ys, color, style, label)
        self.cursor = None
        self.notation = "anglo"

    def set_series(self, series):
        self.series = series
        self.update()

    def _range(self):
        ys = [y for s in self.series for y in s[1] if y is not None and (not self.log or y > 0)]
        if not ys:
            return (0, 1)
        if self.log:
            ys = [math.log10(y) for y in ys]
        lo, hi = min(ys), max(ys)
        if hi - lo < 1e-9:
            lo, hi = lo - 1, hi + 1
        pad = (hi - lo) * 0.08
        return lo - pad, hi + pad

    def _plot_rect(self):
        return QRectF(58, 24, self.width() - 70, self.height() - 50)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), BG)
        pr = self._plot_rect()
        lo, hi = self._range()

        def X(k):
            return pr.left() + (k - 1) / (NUM_KEYS - 1) * pr.width()

        def Y(v):
            if self.log:
                v = math.log10(v)
            return pr.bottom() - (v - lo) / (hi - lo) * pr.height()

        p.setFont(QFont(self.font().family(), 8))
        # grille verticale aux Do
        for k in range(4, NUM_KEYS + 1, 12):
            p.setPen(QPen(GRID, 1))
            p.drawLine(QPointF(X(k), pr.top()), QPointF(X(k), pr.bottom()))
            p.setPen(DIM)
            p.drawText(QRectF(X(k) - 20, pr.bottom() + 2, 40, 14), Qt.AlignCenter, key_name(k, self.notation))
        # grille horizontale
        ticks = self._ticks(lo, hi)
        for t in ticks:
            v = 10 ** t if self.log else t
            y = Y(v)
            p.setPen(QPen(GRID, 1, Qt.DotLine if t else Qt.SolidLine))
            p.drawLine(QPointF(pr.left(), y), QPointF(pr.right(), y))
            p.setPen(DIM)
            lbl = f"{v:.0e}" if self.log else (f"{t:+.0f}" if abs(hi - lo) > 4 else f"{t:+.1f}")
            p.drawText(QRectF(0, y - 7, pr.left() - 4, 14), Qt.AlignRight | Qt.AlignVCenter, lbl)
        p.setPen(TEXT)
        p.drawText(QRectF(pr.left(), 2, pr.width(), 20), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        if self.ylabel:
            p.setPen(DIM)
            p.drawText(QRectF(pr.left(), 2, pr.width(), 20), Qt.AlignRight | Qt.AlignVCenter, self.ylabel)
        # séries
        p.setClipRect(pr.adjusted(-4, -4, 4, 4))
        lx = pr.left() + 8
        for xs, ys, color, style, label in self.series:
            col = QColor(color)
            if style == "line":
                path = QPainterPath()
                first = True
                for x, y in zip(xs, ys):
                    if y is None or (self.log and y <= 0):
                        first = True
                        continue
                    pt = QPointF(X(x), Y(y))
                    if first:
                        path.moveTo(pt)
                        first = False
                    else:
                        path.lineTo(pt)
                p.setPen(QPen(col, 2))
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(col)
                for x, y in zip(xs, ys):
                    if y is None or (self.log and y <= 0):
                        continue
                    p.drawEllipse(QPointF(X(x), Y(y)), 4, 4)
            if label:
                p.setPen(col)
                p.drawText(QRectF(lx, pr.top() + 2, 200, 14), Qt.AlignLeft, "● " + label)
                lx += p.fontMetrics().horizontalAdvance("● " + label) + 16
        if self.cursor:
            p.setPen(QPen(BLUE, 1, Qt.DashLine))
            p.drawLine(QPointF(X(self.cursor), pr.top()), QPointF(X(self.cursor), pr.bottom()))

    @staticmethod
    def _ticks(lo, hi):
        span = hi - lo
        step = 10 ** math.floor(math.log10(span / 5))
        for m in (1, 2, 5, 10):
            if span / (step * m) <= 7:
                step *= m
                break
        t = math.ceil(lo / step) * step
        out = []
        while t <= hi:
            out.append(round(t, 10))
            t += step
        return out

    def mousePressEvent(self, ev):
        pr = self._plot_rect()
        x = ev.position().x()
        if pr.left() <= x <= pr.right():
            k = round(1 + (x - pr.left()) / pr.width() * (NUM_KEYS - 1))
            self.keyClicked.emit(int(k))


class LevelMeter(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(120, 14)
        self.level = -100.0
        self.gate = -62.0

    def set_level(self, db):
        self.level = db
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        r = self.rect()
        p.fillRect(r, PANEL)
        frac = max(0.0, min(1.0, (self.level + 90) / 90))
        g = QLinearGradient(0, 0, r.width(), 0)
        g.setColorAt(0, GREEN)
        g.setColorAt(0.8, AMBER)
        g.setColorAt(1, RED)
        p.fillRect(QRectF(0, 0, r.width() * frac, r.height()), QBrush(g))
        gx = r.width() * (self.gate + 90) / 90
        p.setPen(QPen(TEXT, 1))
        p.drawLine(QPointF(gx, 0), QPointF(gx, r.height()))
