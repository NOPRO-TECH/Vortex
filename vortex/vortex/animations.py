"""Fluid Motion Engine for Vortex Browser using QPropertyAnimation."""

from __future__ import annotations

from typing import Callable, Optional
from PySide6.QtCore import QEasingCurve, QPropertyAnimation
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget


def _store_anim(widget: QWidget, key: str, anim: QPropertyAnimation) -> None:
    """Keep a reference to the animation on the widget to prevent GC."""
    anims = getattr(widget, "_vortex_anims", None)
    if anims is None:
        anims = {}
        setattr(widget, "_vortex_anims", anims)
    old = anims.get(key)
    if old is not None and old.state() == QPropertyAnimation.State.Running:
        old.stop()
    anims[key] = anim


def fade_in(
    widget: QWidget,
    duration: int = 180,
    on_finished: Optional[Callable[[], None]] = None,
) -> QPropertyAnimation:
    """Smoothly fade a widget's opacity from 0.0 to 1.0."""
    effect = widget.graphicsEffect()
    if not isinstance(effect, QGraphicsOpacityEffect):
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)

    effect.setOpacity(0.0)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.OutQuart)

    def _cleanup() -> None:
        if widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)
        if on_finished:
            on_finished()

    anim.finished.connect(_cleanup)
    _store_anim(widget, "opacity", anim)
    anim.start()
    return anim


def fade_out(
    widget: QWidget,
    duration: int = 180,
    on_finished: Optional[Callable[[], None]] = None,
) -> QPropertyAnimation:
    """Smoothly fade a widget's opacity from 1.0 to 0.0."""
    effect = widget.graphicsEffect()
    if not isinstance(effect, QGraphicsOpacityEffect):
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)

    effect.setOpacity(1.0)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration)
    anim.setStartValue(1.0)
    anim.setEndValue(0.0)
    anim.setEasingCurve(QEasingCurve.Type.OutQuart)

    if on_finished:
        anim.finished.connect(on_finished)

    _store_anim(widget, "opacity", anim)
    anim.start()
    return anim


def animate_height(
    widget: QWidget,
    start_h: int,
    end_h: int,
    duration: int = 200,
    on_finished: Optional[Callable[[], None]] = None,
) -> QPropertyAnimation:
    """Animate a widget's maximumHeight between start_h and end_h."""
    widget.setMaximumHeight(start_h)
    anim = QPropertyAnimation(widget, b"maximumHeight", widget)
    anim.setDuration(duration)
    anim.setStartValue(start_h)
    anim.setEndValue(end_h)
    anim.setEasingCurve(QEasingCurve.Type.OutQuart)
    if on_finished:
        anim.finished.connect(on_finished)
    _store_anim(widget, "height", anim)
    anim.start()
    return anim


def animate_width(
    widget: QWidget,
    start_w: int,
    end_w: int,
    duration: int = 220,
    on_finished: Optional[Callable[[], None]] = None,
) -> QPropertyAnimation:
    """Animate a widget's maximumWidth between start_w and end_w."""
    widget.setMaximumWidth(start_w)
    anim = QPropertyAnimation(widget, b"maximumWidth", widget)
    anim.setDuration(duration)
    anim.setStartValue(start_w)
    anim.setEndValue(end_w)
    anim.setEasingCurve(QEasingCurve.Type.OutQuart)
    if on_finished:
        anim.finished.connect(on_finished)
    _store_anim(widget, "width", anim)
    anim.start()
    return anim
