"""A drop-down where any combination of markets can be ticked (the menu stays open while you tick)."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QMenu, QPushButton, QWidgetAction

from ..universe import COMPOSITES, universe_label


def _mnemonic_safe(text: str) -> str:
    return text.replace("&", "&&")  # Qt reads a single & as a keyboard-shortcut marker


class MarketPicker(QPushButton):
    """Tick one or more markets. ``changed`` fires with the ticked names (in list order) whenever they change."""

    changed = Signal(list)

    def __init__(self, items: list[str], selected: list[str] | None = None, parent=None):
        super().__init__(parent)
        self._items = list(items)
        self._boxes: dict[str, QCheckBox] = {}
        self.setMinimumWidth(230)
        menu = QMenu(self)
        for name in self._items:
            box = QCheckBox(_mnemonic_safe(name))
            box.setStyleSheet("margin: 3px 14px 3px 10px;")
            box.toggled.connect(self._on_toggled)
            act = QWidgetAction(menu)
            act.setDefaultWidget(box)
            menu.addAction(act)
            self._boxes[name] = box
        if len(self._items) > 1:
            menu.addSeparator()
            for label, parts in COMPOSITES.items():
                if all(p in self._items for p in parts):
                    menu.addAction(_mnemonic_safe(label)).triggered.connect(
                        lambda _=False, p=list(parts): self.set_markets(p))
            menu.addAction("Select all").triggered.connect(lambda: self.set_markets(self._items))
            menu.addAction("Clear").triggered.connect(lambda: self.set_markets([]))
        self.setMenu(menu)
        self.setToolTip("Tick every market you want in the scan. Stocks that are in more than one are scanned once.")
        self.set_markets(selected if selected else self._items[:1], notify=False)

    # ------------------------------------------------------------------
    def items(self) -> list[str]:
        return list(self._items)

    def markets(self) -> list[str]:
        return [n for n in self._items if self._boxes[n].isChecked()]

    def label(self) -> str:
        return universe_label(self.markets())

    def set_markets(self, names: list[str], notify: bool = True) -> None:
        before = self.markets()
        want = set(names)
        for n, box in self._boxes.items():
            box.blockSignals(True)
            box.setChecked(n in want)
            box.blockSignals(False)
        self._refresh()
        if notify and self.markets() != before:
            self.changed.emit(self.markets())

    def _on_toggled(self, _checked: bool) -> None:
        self._refresh()
        self.changed.emit(self.markets())

    def _refresh(self) -> None:
        sel = self.markets()
        self.setText(_mnemonic_safe(universe_label(sel)) if sel else "Choose markets…")
        self.setToolTip("Tick every market you want in the scan. Stocks that are in more than one are scanned once."
                        + ("\n\nSelected: " + ", ".join(sel) if len(sel) > 2 else ""))
