"""QApplication setup, persistent profile, HyDE accent detector, and QSS loader."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEngineSettings
from PySide6.QtWidgets import QApplication

from vortex.shield import VortexShieldInterceptor
from vortex.window import VortexWindow

DEFAULT_ACCENT = "#5b7a59"


def detect_hyde_accent() -> str:
    """Read HyDE's dynamic GTK4/Qt6 accent color on Linux, else return Nixel Electric Cyan."""
    hex_re = re.compile(r"#[0-9a-fA-F]{6}\b")

    gtk4_css = Path.home() / ".config" / "gtk-4.0" / "gtk.css"
    if gtk4_css.exists():
        try:
            text = gtk4_css.read_text(encoding="utf-8", errors="ignore")
            for line in text.splitlines():
                if "accent" in line.lower():
                    m = hex_re.search(line)
                    if m:
                        return m.group(0)
        except OSError:
            pass

    qt6ct_dir = Path.home() / ".config" / "qt6ct" / "colors"
    if qt6ct_dir.is_dir():
        for conf in qt6ct_dir.glob("*.conf"):
            try:
                text = conf.read_text(encoding="utf-8", errors="ignore")
                m = hex_re.search(text)
                if m:
                    return m.group(0)
            except OSError:
                pass

    return DEFAULT_ACCENT


def load_stylesheet(accent: str) -> str:
    """Load style.qss and inject the active accent color."""
    qss_path = Path(__file__).resolve().parent / "style.qss"
    if not qss_path.exists():
        return ""
    return qss_path.read_text(encoding="utf-8").replace("{{ACCENT}}", accent)


def create_persistent_profile(app: QApplication) -> QWebEngineProfile:
    """Configure persistent QWebEngineProfile stored at ~/.local/share/nixelos/vortex/profile."""
    profile_dir = Path.home() / ".local" / "share" / "nixelos" / "vortex" / "profile"
    profile_dir.mkdir(parents=True, exist_ok=True)

    profile = QWebEngineProfile("NixelVortex", app)
    profile.setPersistentStoragePath(str(profile_dir))
    profile.setCachePath(str(profile_dir / "cache"))
    profile.setPersistentCookiesPolicy(
        QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies
    )

    settings = profile.settings()
    settings.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)
    settings.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
    settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, True)
    return profile


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("Vortex")
    app.setOrganizationName("NixelOS")
    app.setDesktopFileName("org.nixelos.Vortex")

    icon_path = Path(__file__).resolve().parent.parent / "data" / "org.nixelos.Vortex.svg"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    accent = detect_hyde_accent()
    app.setStyleSheet(load_stylesheet(accent))

    profile = create_persistent_profile(app)
    shield = VortexShieldInterceptor(profile)
    profile.setUrlRequestInterceptor(shield)

    initial_url: Optional[str] = sys.argv[1] if len(sys.argv) > 1 else None
    window = VortexWindow(profile=profile, shield=shield, initial_url=initial_url)
    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
