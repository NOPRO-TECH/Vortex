"""Spotlight/RayCast-style Command Palette (Ctrl+K / Ctrl+Shift+P) for Vortex."""

from __future__ import annotations

from typing import Callable, List, Tuple
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)


class CommandPalette(QDialog):
    """Floating modal overlay with fuzzy search for tabs, bookmarks, and actions."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("CommandPalette")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Popup)
        self.setFixedSize(560, 380)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        self.search_input = QLineEdit()
        self.search_input.setObjectName("PaletteInput")
        self.search_input.setPlaceholderText("Type a command, tab, bookmark, or URL...")
        layout.addWidget(self.search_input)

        self.list_widget = QListWidget()
        self.list_widget.setObjectName("PaletteList")
        layout.addWidget(self.list_widget)

        self._items: List[Tuple[str, Callable[[], None]]] = []

        self.search_input.textChanged.connect(self._filter_items)
        self.search_input.returnPressed.connect(self._execute_selected)
        self.list_widget.itemActivated.connect(lambda _: self._execute_selected())

    def set_entries(self, entries: List[Tuple[str, Callable[[], None]]]) -> None:
        self._items = entries
        self.search_input.clear()
        self._filter_items("")
        self.search_input.setFocus()

    @staticmethod
    def _fuzzy_match(query: str, text: str) -> bool:
        if not query:
            return True
        q = query.lower()
        t = text.lower()
        if q in t:
            return True
        it = iter(t)
        return all(ch in it for ch in q)

    def _filter_items(self, text: str) -> None:
        self.list_widget.clear()
        for idx, (label, _) in enumerate(self._items):
            if self._fuzzy_match(text, label):
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, idx)
                self.list_widget.addItem(item)
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)

    def _execute_selected(self) -> None:
        current = self.list_widget.currentItem()
        if current is not None:
            idx = current.data(Qt.ItemDataRole.UserRole)
            _, callback = self._items[idx]
            self.accept()
            callback()
        else:
            self.reject()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Down:
            row = self.list_widget.currentRow()
            if row < self.list_widget.count() - 1:
                self.list_widget.setCurrentRow(row + 1)
            return
        if event.key() == Qt.Key.Key_Up:
            row = self.list_widget.currentRow()
            if row > 0:
                self.list_widget.setCurrentRow(row - 1)
            return
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)
