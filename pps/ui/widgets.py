from __future__ import annotations

import math

from PySide6.QtCore import QRectF, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QTableWidgetItem, QWidget

from . import theme


class NumItem(QTableWidgetItem):
    """Table item that sorts numerically but displays formatted text."""

    def __init__(self, value, text: str | None = None):
        super().__init__(text if text is not None else ("" if value is None else str(value)))
        try:
            self.value = float(value)
            if self.value != self.value:  # NaN sorts last
                self.value = float("-inf")
        except (TypeError, ValueError):
            self.value = float("-inf")
        self.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

    def __lt__(self, other):
        if isinstance(other, NumItem):
            return bool(self.value < other.value)
        return bool(self.text() < other.text())


class Worker(QThread):
    """Run ``fn(progress, cancelled)`` in a background thread."""
    progress = Signal(int, int, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            res = self.fn(lambda i, n, msg: self.progress.emit(int(i), int(n), str(msg)), lambda: self._cancel)
            self.done.emit(res)
        except Exception as ex:  # surfaced in the UI
            import traceback
            self.failed.emit(f"{ex}\n\n{traceback.format_exc(limit=3)}")


def psi_color(v: float) -> str:
    return theme.GREEN if v >= 70 else (theme.AMBER if v >= 50 else theme.RED)


class PsiGauge(QWidget):
    """Semi-circular P.S.I. gauge."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.value: float | None = None
        self.label = "P.S.I."
        self.setMinimumSize(200, 130)

    def set_value(self, v: float | None):
        self.value = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        size = max(60, min(w - 20, (h - 44) * 2))
        rect = QRectF((w - size) / 2, 12, size, size)
        thick = max(10, size * 0.09)
        # background arc segments
        for start, end, col in ((0, 50, theme.RED), (50, 70, theme.AMBER), (70, 100, theme.GREEN)):
            pen = QPen(QColor(col))
            pen.setWidthF(thick)
            pen.setCapStyle(Qt.FlatCap)
            c = QColor(col)
            c.setAlpha(55)
            pen.setColor(c)
            p.setPen(pen)
            p.drawArc(rect, int((180 - start * 1.8) * 16), int(-(end - start) * 1.8 * 16))
        if self.value is not None:
            v = max(0.0, min(100.0, self.value))
            pen = QPen(QColor(psi_color(v)))
            pen.setWidthF(thick)
            pen.setCapStyle(Qt.FlatCap)
            p.setPen(pen)
            p.drawArc(rect, 180 * 16, int(-v * 1.8 * 16))
            # needle
            ang = math.radians(180 - v * 1.8)
            cx, cy = rect.center().x(), rect.center().y()
            r = size / 2 - thick * 1.4
            pen = QPen(QColor(theme.TEXT))
            pen.setWidthF(2.5)
            p.setPen(pen)
            p.drawLine(int(cx), int(cy), int(cx + r * math.cos(ang)), int(cy - r * math.sin(ang)))
            p.setBrush(QColor(theme.TEXT))
            p.drawEllipse(QRectF(cx - 5, cy - 5, 10, 10))
        # text
        p.setPen(QColor(theme.TEXT))
        f = QFont()
        f.setPixelSize(int(size * 0.17))
        f.setBold(True)
        p.setFont(f)
        txt = "—" if self.value is None else f"{self.value:.0f}"
        cy = rect.center().y()
        p.drawText(QRectF(0, cy - size * 0.36, w, size * 0.2), Qt.AlignCenter, txt)
        f.setPixelSize(max(11, int(size * 0.07)))
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0, cy + 12, w, 20), Qt.AlignCenter, self.label)
        p.end()


class ComponentBars(QWidget):
    """Horizontal mini-bars for the PSI component breakdown."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items: list[tuple[str, float, float]] = []
        self.setMinimumHeight(150)

    def set_items(self, items):
        self.items = items
        self.setMinimumHeight(22 * max(1, len(items)) + 6)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        lab_w, val_w = 110, 52
        f = QFont()
        f.setPixelSize(12)
        p.setFont(f)
        for i, (name, val, mx) in enumerate(self.items):
            y = 4 + i * 22
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(0, y, lab_w, 18), Qt.AlignVCenter | Qt.AlignLeft, name)
            bw = max(10, w - lab_w - val_w - 8)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.PANEL2))
            p.drawRoundedRect(QRectF(lab_w, y + 4, bw, 10), 4, 4)
            frac = 0 if mx <= 0 else max(0.0, min(1.0, val / mx))
            p.setBrush(QColor(psi_color(frac * 100)))
            p.drawRoundedRect(QRectF(lab_w, y + 4, bw * frac, 10), 4, 4)
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(w - val_w, y, val_w, 18), Qt.AlignVCenter | Qt.AlignRight, f"{val:.1f}/{mx:.0f}")
        p.end()
