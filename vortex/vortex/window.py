"""Frameless main window, Split-View, Scratchpad, toolbars, and drawers for Vortex."""

from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional, Tuple
from PySide6.QtCore import QEvent, QPoint, QRect, QStringListModel, Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence, QMouseEvent, QShortcut
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest, QWebEnginePage, QWebEngineProfile
from PySide6.QtWidgets import (
    QCompleter,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from vortex.animations import animate_height, animate_width, fade_in, fade_out
from vortex.browser_tab import VortexBrowserTab
from vortex.command_palette import CommandPalette
from vortex.shield import VortexShieldInterceptor

CONFIG_DIR = Path.home() / ".config" / "nixelos" / "vortex"
SCRATCHPAD_PATH = CONFIG_DIR / "scratchpad.md"
BOOKMARKS_PATH = CONFIG_DIR / "bookmarks.json"
NEWTAB_PATH = Path(__file__).resolve().parent / "assets" / "newtab.html"


class _TitleStrip(QWidget):
    """Draggable top title/tab strip using native startSystemMove()."""

    def __init__(self, window: "VortexWindow") -> None:
        super().__init__(window)
        self._window = window
        self.setObjectName("TitleBar")
        self.setFixedHeight(42)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self._window.windowHandle()
            if handle is not None:
                handle.startSystemMove()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._window.toggle_maximize()
        super().mouseDoubleClickEvent(event)


class VortexWindow(QMainWindow):
    """Main frameless browser window for Vortex."""

    def __init__(
        self,
        profile: QWebEngineProfile,
        shield: VortexShieldInterceptor,
        initial_url: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.profile = profile
        self.shield = shield
        self.setWindowTitle("Vortex")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.resize(1360, 860)
        self.setMinimumSize(780, 520)

        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self._history_urls: List[str] = []
        self._bookmarks: List[Tuple[str, str]] = self._load_bookmarks()
        self._bookmarks_open = False
        self._scratchpad_open = False
        self._split_open = False
        self._split_tab: Optional[VortexBrowserTab] = None
        self._last_download_path: Optional[Path] = None

        self._build_ui()
        self._setup_shortcuts()
        self._connect_signals()

        self.add_new_tab(initial_url)

    # ------------------------------------------------------------------ UI Setup
    def _build_ui(self) -> None:
        container = QWidget()
        container.setObjectName("MainContainer")
        self.setCentralWidget(container)

        root_layout = QVBoxLayout(container)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Top Title & Tab Strip
        self.title_bar = _TitleStrip(self)
        title_layout = QHBoxLayout(self.title_bar)
        title_layout.setContentsMargins(10, 0, 8, 0)
        title_layout.setSpacing(6)

        self.tab_bar = QTabBar()
        self.tab_bar.setDocumentMode(True)
        self.tab_bar.setTabsClosable(True)
        self.tab_bar.setMovable(True)
        self.tab_bar.setElideMode(Qt.TextElideMode.ElideRight)
        self.tab_bar.setExpanding(False)
        self.tab_bar.installEventFilter(self)

        self.new_tab_btn = QPushButton("+")
        self.new_tab_btn.setObjectName("NewTabBtn")
        self.new_tab_btn.setFixedSize(28, 28)
        self.new_tab_btn.setToolTip("New Tab (Ctrl+T)")

        title_layout.addWidget(self.tab_bar)
        title_layout.addWidget(self.new_tab_btn)
        title_layout.addStretch(1)

        # Window Controls
        self.min_btn = QPushButton("—")
        self.min_btn.setObjectName("WinBtn")
        self.min_btn.setFixedSize(30, 28)
        self.max_btn = QPushButton("□")
        self.max_btn.setObjectName("WinBtn")
        self.max_btn.setFixedSize(30, 28)
        self.close_btn = QPushButton("✕")
        self.close_btn.setObjectName("WinCloseBtn")
        self.close_btn.setFixedSize(30, 28)

        title_layout.addWidget(self.min_btn)
        title_layout.addWidget(self.max_btn)
        title_layout.addWidget(self.close_btn)
        root_layout.addWidget(self.title_bar)

        # 2. Navigation Bar
        self.nav_bar = QWidget()
        self.nav_bar.setObjectName("NavBar")
        self.nav_bar.setFixedHeight(44)
        nav_layout = QHBoxLayout(self.nav_bar)
        nav_layout.setContentsMargins(10, 5, 10, 5)
        nav_layout.setSpacing(6)

        self.back_btn = QPushButton("←")
        self.back_btn.setObjectName("NavBtn")
        self.fwd_btn = QPushButton("→")
        self.fwd_btn.setObjectName("NavBtn")
        self.reload_btn = QPushButton("↻")
        self.reload_btn.setObjectName("NavBtn")
        self.home_btn = QPushButton("⌂")
        self.home_btn.setObjectName("NavBtn")

        for btn in (self.back_btn, self.fwd_btn, self.reload_btn, self.home_btn):
            btn.setFixedSize(30, 30)
            nav_layout.addWidget(btn)

        # Smart Omnibox
        self.omnibox_wrap = QWidget()
        self.omnibox_wrap.setObjectName("OmniboxContainer")
        omni_layout = QHBoxLayout(self.omnibox_wrap)
        omni_layout.setContentsMargins(6, 0, 6, 0)
        omni_layout.setSpacing(4)

        self.https_badge = QLabel("🔒")
        self.https_badge.setObjectName("HttpsBadge")
        self.omnibox = QLineEdit()
        self.omnibox.setObjectName("Omnibox")
        self.omnibox.setPlaceholderText("Search DuckDuckGo or enter URL...")

        self._completer_model = QStringListModel(self._history_urls, self)
        self._completer = QCompleter(self._completer_model, self)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.omnibox.setCompleter(self._completer)

        self.shield_badge = QPushButton("🛡 0")
        self.shield_badge.setObjectName("ShieldBadge")
        self.shield_badge.setToolTip("Privacy Shield: Trackers Blocked")

        self.bookmark_star = QPushButton("☆")
        self.bookmark_star.setObjectName("BookmarkStar")
        self.bookmark_star.setToolTip("Bookmark this page")

        omni_layout.addWidget(self.https_badge)
        omni_layout.addWidget(self.omnibox, 1)
        omni_layout.addWidget(self.shield_badge)
        omni_layout.addWidget(self.bookmark_star)
        nav_layout.addWidget(self.omnibox_wrap, 1)

        # Signature Feature Buttons
        self.split_btn = QPushButton("◫")
        self.split_btn.setObjectName("NavBtn")
        self.split_btn.setCheckable(True)
        self.split_btn.setFixedSize(32, 30)
        self.split_btn.setToolTip("Split-View Mode (Ctrl+Shift+S)")

        self.swap_split_btn = QPushButton("⇄")
        self.swap_split_btn.setObjectName("NavBtn")
        self.swap_split_btn.setFixedSize(32, 30)
        self.swap_split_btn.setToolTip("Swap Split Panes")
        self.swap_split_btn.setVisible(False)

        self.zen_btn = QPushButton("✦")
        self.zen_btn.setObjectName("NavBtn")
        self.zen_btn.setFixedSize(32, 30)
        self.zen_btn.setToolTip("Zen Reader Mode (Alt+R)")

        self.scratch_btn = QPushButton("✎")
        self.scratch_btn.setObjectName("NavBtn")
        self.scratch_btn.setCheckable(True)
        self.scratch_btn.setFixedSize(32, 30)
        self.scratch_btn.setToolTip("Scratchpad Drawer (Ctrl+Shift+N)")

        self.palette_btn = QPushButton("⌘")
        self.palette_btn.setObjectName("NavBtn")
        self.palette_btn.setFixedSize(32, 30)
        self.palette_btn.setToolTip("Command Palette (Ctrl+K)")

        for btn in (
            self.split_btn,
            self.swap_split_btn,
            self.zen_btn,
            self.scratch_btn,
            self.palette_btn,
        ):
            nav_layout.addWidget(btn)

        root_layout.addWidget(self.nav_bar)

        # 3. Top 2px Glowing Accent Progress Line
        self.load_progress = QProgressBar()
        self.load_progress.setObjectName("LoadProgress")
        self.load_progress.setTextVisible(False)
        self.load_progress.setRange(0, 100)
        self.load_progress.setValue(0)
        self.load_progress.setVisible(False)
        root_layout.addWidget(self.load_progress)

        # 4. Animated Bookmarks Bar (0px <-> 36px)
        self.bookmarks_bar = QWidget()
        self.bookmarks_bar.setObjectName("BookmarksBar")
        self.bookmarks_bar.setMaximumHeight(0)
        self.bookmarks_layout = QHBoxLayout(self.bookmarks_bar)
        self.bookmarks_layout.setContentsMargins(10, 4, 10, 4)
        self.bookmarks_layout.setSpacing(6)
        self._rebuild_bookmarks_bar()
        root_layout.addWidget(self.bookmarks_bar)

        # 5. Main Content Area (Web Splitter + DevTools + Scratchpad Drawer)
        content_row = QWidget()
        content_layout = QHBoxLayout(content_row)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.web_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.tab_stack = QStackedWidget()

        self.web_splitter.addWidget(self.tab_stack)
        self.main_splitter.addWidget(self.web_splitter)

        # Scratchpad Side Drawer (0px <-> 340px)
        self.scratchpad_drawer = QWidget()
        self.scratchpad_drawer.setObjectName("ScratchpadDrawer")
        self.scratchpad_drawer.setMaximumWidth(0)
        sp_layout = QVBoxLayout(self.scratchpad_drawer)
        sp_layout.setContentsMargins(12, 12, 12, 12)
        sp_layout.setSpacing(8)

        sp_header = QHBoxLayout()
        sp_title = QLabel("Scratchpad")
        sp_title.setStyleSheet("font-weight: 600; font-size: 13px; color: #ffffff;")
        self.clip_url_btn = QPushButton("Clip Current URL")
        self.clip_url_btn.setObjectName("ShieldBadge")
        sp_header.addWidget(sp_title)
        sp_header.addStretch()
        sp_header.addWidget(self.clip_url_btn)
        sp_layout.addLayout(sp_header)

        self.scratchpad_edit = QPlainTextEdit()
        self.scratchpad_edit.setObjectName("ScratchpadEditor")
        self.scratchpad_edit.setPlaceholderText("Jot quick notes, paste links, or clip URLs...")
        if SCRATCHPAD_PATH.exists():
            self.scratchpad_edit.setPlainText(SCRATCHPAD_PATH.read_text(encoding="utf-8"))
        sp_layout.addWidget(self.scratchpad_edit, 1)

        content_layout.addWidget(self.main_splitter, 1)
        content_layout.addWidget(self.scratchpad_drawer)
        root_layout.addWidget(content_row, 1)

        # 6. Inline Find-in-Page Bar (Ctrl+F)
        self.find_bar = QWidget()
        self.find_bar.setObjectName("FindBar")
        self.find_bar.setVisible(False)
        self.find_bar.setFixedHeight(40)
        find_layout = QHBoxLayout(self.find_bar)
        find_layout.setContentsMargins(12, 4, 12, 4)
        find_layout.setSpacing(8)

        self.find_input = QLineEdit()
        self.find_input.setObjectName("FindInput")
        self.find_input.setPlaceholderText("Find in page...")
        self.find_prev_btn = QPushButton("↑")
        self.find_prev_btn.setObjectName("NavBtn")
        self.find_next_btn = QPushButton("↓")
        self.find_next_btn.setObjectName("NavBtn")
        self.find_close_btn = QPushButton("✕")
        self.find_close_btn.setObjectName("NavBtn")

        find_layout.addWidget(self.find_input, 1)
        find_layout.addWidget(self.find_prev_btn)
        find_layout.addWidget(self.find_next_btn)
        find_layout.addWidget(self.find_close_btn)
        root_layout.addWidget(self.find_bar)

        # 7. Animated Download Drawer (0px <-> 46px)
        self.download_drawer = QWidget()
        self.download_drawer.setObjectName("DownloadDrawer")
        self.download_drawer.setMaximumHeight(0)
        dl_layout = QHBoxLayout(self.download_drawer)
        dl_layout.setContentsMargins(12, 6, 12, 6)
        dl_layout.setSpacing(10)

        self.dl_label = QLabel("Downloading...")
        self.dl_progress = QProgressBar()
        self.dl_progress.setObjectName("DownloadProgress")
        self.dl_progress.setFixedWidth(220)
        self.dl_open_btn = QPushButton("Open File")
        self.dl_open_btn.setObjectName("ShieldBadge")
        self.dl_open_btn.setEnabled(False)
        self.dl_close_btn = QPushButton("✕")
        self.dl_close_btn.setObjectName("NavBtn")

        dl_layout.addWidget(self.dl_label, 1)
        dl_layout.addWidget(self.dl_progress)
        dl_layout.addWidget(self.dl_open_btn)
        dl_layout.addWidget(self.dl_close_btn)
        root_layout.addWidget(self.download_drawer)

    def _connect_signals(self) -> None:
        self.new_tab_btn.clicked.connect(lambda: self.add_new_tab())
        self.tab_bar.tabCloseRequested.connect(self.close_tab)
        self.tab_bar.currentChanged.connect(self._on_tab_changed)
        self.tab_bar.tabMoved.connect(self._on_tab_moved)

        self.min_btn.clicked.connect(self.showMinimized)
        self.max_btn.clicked.connect(self.toggle_maximize)
        self.close_btn.clicked.connect(self.close)

        self.back_btn.clicked.connect(lambda: self.current_tab() and self.current_tab().back())
        self.fwd_btn.clicked.connect(lambda: self.current_tab() and self.current_tab().forward())
        self.reload_btn.clicked.connect(lambda: self.current_tab() and self.current_tab().reload())
        self.home_btn.clicked.connect(self.navigate_home)

        self.omnibox.returnPressed.connect(self._navigate_from_omnibox)
        self.bookmark_star.clicked.connect(self.toggle_current_bookmark)
        self.shield_badge.clicked.connect(self.toggle_shield)

        self.split_btn.clicked.connect(self.toggle_split_view)
        self.swap_split_btn.clicked.connect(self.swap_split_panes)
        self.zen_btn.clicked.connect(self.toggle_zen_reader)
        self.scratch_btn.clicked.connect(self.toggle_scratchpad)
        self.palette_btn.clicked.connect(self.open_command_palette)

        self.clip_url_btn.clicked.connect(self.clip_current_url)
        self.scratchpad_edit.textChanged.connect(self._save_scratchpad)

        self.find_input.textChanged.connect(lambda t: self._find_in_page(t, False))
        self.find_input.returnPressed.connect(lambda: self._find_in_page(self.find_input.text(), False))
        self.find_next_btn.clicked.connect(lambda: self._find_in_page(self.find_input.text(), False))
        self.find_prev_btn.clicked.connect(lambda: self._find_in_page(self.find_input.text(), True))
        self.find_close_btn.clicked.connect(lambda: self.find_bar.setVisible(False))

        self.dl_open_btn.clicked.connect(self._open_last_download)
        self.dl_close_btn.clicked.connect(lambda: animate_height(self.download_drawer, 46, 0, 220))

        self.shield.blocked_count_changed.connect(
            lambda c: self.shield_badge.setText(f"🛡 {c}")
        )
        self.profile.downloadRequested.connect(self._handle_download)

    def _setup_shortcuts(self) -> None:
        shortcuts = [
            ("Ctrl+T", lambda: self.add_new_tab()),
            ("Ctrl+W", lambda: self.close_tab(self.tab_bar.currentIndex())),
            ("Ctrl+L", self._focus_omnibox),
            ("Ctrl+Tab", self._next_tab),
            ("Ctrl+Shift+Tab", self._prev_tab),
            ("Ctrl+B", self.toggle_bookmarks_bar),
            ("Ctrl+Shift+S", self.toggle_split_view),
            ("Ctrl+Shift+N", self.toggle_scratchpad),
            ("Alt+R", self.toggle_zen_reader),
            ("Ctrl+K", self.open_command_palette),
            ("Ctrl+Shift+P", self.open_command_palette),
            ("Ctrl+F", self._toggle_find_bar),
            ("F12", self.toggle_devtools),
            ("F11", self.toggle_fullscreen),
            ("Ctrl+=", lambda: self._adjust_zoom(0.1)),
            ("Ctrl++", lambda: self._adjust_zoom(0.1)),
            ("Ctrl+-", lambda: self._adjust_zoom(-0.1)),
            ("Ctrl+0", lambda: self._reset_zoom()),
        ]
        for seq, cb in shortcuts:
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(cb)

    # ------------------------------------------------------------------ Tabs
    def current_tab(self) -> Optional[VortexBrowserTab]:
        w = self.tab_stack.currentWidget()
        return w if isinstance(w, VortexBrowserTab) else None

    def _create_tab_for_popup(self) -> QWebEnginePage:
        tab = self.add_new_tab(url=None, load_home=False)
        return tab.page()

    def add_new_tab(self, url: Optional[str] = None, load_home: bool = True) -> VortexBrowserTab:
        tab = VortexBrowserTab(self.profile, self._create_tab_for_popup, self)
        self.tab_stack.addWidget(tab)
        idx = self.tab_bar.addTab("New Tab")
        self.tab_bar.setCurrentIndex(idx)
        self.tab_stack.setCurrentWidget(tab)

        tab.titleChanged.connect(lambda title, t=tab: self._update_tab_title(t, title))
        tab.iconChanged.connect(lambda icon, t=tab: self._update_tab_icon(t, icon))
        tab.urlChanged.connect(lambda qurl, t=tab: self._on_tab_url_changed(t, qurl))
        tab.loadProgress.connect(lambda p, t=tab: self._on_load_progress(t, p))
        tab.loadFinished.connect(lambda ok, t=tab: self._on_load_finished(t, ok))

        fade_in(tab, duration=180)

        if url:
            self._load_url_in_tab(tab, url)
        elif load_home:
            tab.setUrl(QUrl.fromLocalFile(str(NEWTAB_PATH)))
        return tab

    def close_tab(self, index: int) -> None:
        if self.tab_bar.count() <= 1:
            self.close()
            return
        widget = self.tab_stack.widget(index)
        self.tab_bar.removeTab(index)
        if widget is not None:
            self.tab_stack.removeWidget(widget)
            widget.deleteLater()

    def _on_tab_changed(self, index: int) -> None:
        if 0 <= index < self.tab_stack.count():
            self.tab_stack.setCurrentIndex(index)
            tab = self.current_tab()
            if tab is not None:
                self._sync_omnibox(tab.url())

    def _on_tab_moved(self, from_idx: int, to_idx: int) -> None:
        w = self.tab_stack.widget(from_idx)
        if w is not None:
            self.tab_stack.removeWidget(w)
            self.tab_stack.insertWidget(to_idx, w)
            self.tab_stack.setCurrentIndex(self.tab_bar.currentIndex())

    def _update_tab_title(self, tab: VortexBrowserTab, title: str) -> None:
        idx = self.tab_stack.indexOf(tab)
        if idx >= 0:
            short = (title[:22] + "…") if len(title) > 23 else (title or "New Tab")
            self.tab_bar.setTabText(idx, short)
            self.tab_bar.setTabToolTip(idx, title)

    def _update_tab_icon(self, tab: VortexBrowserTab, icon: QIcon) -> None:
        idx = self.tab_stack.indexOf(tab)
        if idx >= 0:
            self.tab_bar.setTabIcon(idx, icon)

    def _on_tab_url_changed(self, tab: VortexBrowserTab, qurl: QUrl) -> None:
        s = qurl.toString()
        if s and not s.startswith("file://") and s not in self._history_urls:
            self._history_urls.append(s)
            self._completer_model.setStringList(self._history_urls)
        if tab is self.current_tab():
            self._sync_omnibox(qurl)

    def _on_load_progress(self, tab: VortexBrowserTab, progress: int) -> None:
        if tab is not self.current_tab():
            return
        if not self.load_progress.isVisible():
            self.load_progress.setVisible(True)
        self.load_progress.setValue(progress)

    def _get_local_wallpapers(self) -> List[str]:
        exts = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
        dirs = [
            Path(__file__).resolve().parent.parent / "wallpapers",
            Path(__file__).resolve().parent / "assets" / "wallpapers",
        ]
        urls: List[str] = []
        for d in dirs:
            if d.is_dir():
                for p in sorted(d.iterdir()):
                    if p.is_file() and p.suffix.lower() in exts:
                        urls.append(QUrl.fromLocalFile(str(p)).toString())
        return urls

    def _on_load_finished(self, tab: VortexBrowserTab, _ok: bool) -> None:
        if tab.url().toString().endswith("newtab.html"):
            wps = self._get_local_wallpapers()
            if wps:
                js = f"window.setVortexWallpapers && window.setVortexWallpapers({json.dumps(wps)});"
                tab.page().runJavaScript(js)
        if tab is self.current_tab():
            self.load_progress.setValue(100)
            fade_out(self.load_progress, 180, lambda: self.load_progress.setVisible(False))

    # ------------------------------------------------------------------ Navigation
    def _sync_omnibox(self, qurl: QUrl) -> None:
        s = qurl.toString()
        if s.endswith("newtab.html"):
            self.omnibox.clear()
            self.https_badge.setText("✦")
        else:
            self.omnibox.setText(s)
            self.https_badge.setText("🔒" if qurl.scheme() == "https" else "ⓘ")
        is_bm = any(u == s for _, u in self._bookmarks)
        self.bookmark_star.setText("★" if is_bm else "☆")

    def _load_url_in_tab(self, tab: VortexBrowserTab, raw: str) -> None:
        text = raw.strip()
        if not text:
            return
        if text.startswith(("http://", "https://", "file://")):
            tab.setUrl(QUrl(text))
        elif "." in text and " " not in text:
            tab.setUrl(QUrl(f"https://{text}"))
        else:
            tab.setUrl(QUrl(f"https://duckduckgo.com/?q={text}"))

    def _navigate_from_omnibox(self) -> None:
        tab = self.current_tab()
        if tab is not None:
            self._load_url_in_tab(tab, self.omnibox.text())

    def navigate_home(self) -> None:
        tab = self.current_tab()
        if tab is not None:
            tab.setUrl(QUrl.fromLocalFile(str(NEWTAB_PATH)))

    def _focus_omnibox(self) -> None:
        self.omnibox.setFocus()
        self.omnibox.selectAll()

    def _next_tab(self) -> None:
        count = self.tab_bar.count()
        if count > 1:
            self.tab_bar.setCurrentIndex((self.tab_bar.currentIndex() + 1) % count)

    def _prev_tab(self) -> None:
        count = self.tab_bar.count()
        if count > 1:
            self.tab_bar.setCurrentIndex((self.tab_bar.currentIndex() - 1) % count)

    # ------------------------------------------------------------------ Signature Features
    def toggle_split_view(self) -> None:
        if not self._split_open:
            self._split_open = True
            self.split_btn.setChecked(True)
            self.swap_split_btn.setVisible(True)
            if self._split_tab is None:
                self._split_tab = VortexBrowserTab(self.profile, self._create_tab_for_popup, self)
                self._split_tab.setUrl(QUrl.fromLocalFile(str(NEWTAB_PATH)))
            self.web_splitter.addWidget(self._split_tab)
            self._split_tab.show()
            fade_in(self._split_tab, 200)
            self.web_splitter.setSizes([1, 1])
        else:
            self._split_open = False
            self.split_btn.setChecked(False)
            self.swap_split_btn.setVisible(False)
            if self._split_tab is not None:
                self._split_tab.hide()
                self._split_tab.setParent(None)

    def swap_split_panes(self) -> None:
        if self._split_open and self.web_splitter.count() == 2:
            w0 = self.web_splitter.widget(0)
            self.web_splitter.insertWidget(1, w0)

    def toggle_scratchpad(self) -> None:
        self._scratchpad_open = not self._scratchpad_open
        self.scratch_btn.setChecked(self._scratchpad_open)
        if self._scratchpad_open:
            animate_width(self.scratchpad_drawer, 0, 340, 220)
        else:
            animate_width(self.scratchpad_drawer, 340, 0, 220)

    def clip_current_url(self) -> None:
        tab = self.current_tab()
        if tab is None:
            return
        title = tab.title() or "Untitled"
        url = tab.url().toString()
        self.scratchpad_edit.appendPlainText(f"- [{title}]({url})")

    def _save_scratchpad(self) -> None:
        SCRATCHPAD_PATH.write_text(self.scratchpad_edit.toPlainText(), encoding="utf-8")

    def toggle_zen_reader(self) -> None:
        tab = self.current_tab()
        if tab is not None:
            tab.toggle_zen_reader()

    def toggle_shield(self) -> None:
        self.shield.enabled = not self.shield.enabled
        state = f"🛡 {self.shield.blocked_count}" if self.shield.enabled else "🛡 Off"
        self.shield_badge.setText(state)

    def open_command_palette(self) -> None:
        palette = CommandPalette(self)
        entries: List[Tuple[str, object]] = [
            ("Action: Toggle Split-View Mode (Ctrl+Shift+S)", self.toggle_split_view),
            ("Action: Toggle Scratchpad Drawer (Ctrl+Shift+N)", self.toggle_scratchpad),
            ("Action: Activate Zen Reader Mode (Alt+R)", self.toggle_zen_reader),
            ("Action: Toggle Bookmarks Bar (Ctrl+B)", self.toggle_bookmarks_bar),
            ("Action: Clear HTTP Cache", self.profile.clearHttpCache),
            ("Action: New Tab (Ctrl+T)", lambda: self.add_new_tab()),
        ]
        for i in range(self.tab_bar.count()):
            title = self.tab_bar.tabText(i)
            entries.append((f"Tab: {title}", lambda idx=i: self.tab_bar.setCurrentIndex(idx)))
        for title, url in self._bookmarks:
            entries.append((f"Bookmark: {title} ({url})", lambda u=url: self.add_new_tab(u)))

        palette.set_entries(entries)  # type: ignore[arg-type]
        center = self.geometry().center() - QPoint(palette.width() // 2, palette.height() // 2)
        palette.move(center)
        palette.exec()

    # ------------------------------------------------------------------ Bookmarks
    def _load_bookmarks(self) -> List[Tuple[str, str]]:
        if BOOKMARKS_PATH.exists():
            try:
                data = json.loads(BOOKMARKS_PATH.read_text(encoding="utf-8"))
                return [(str(item[0]), str(item[1])) for item in data]
            except Exception:
                pass
        return [
            ("GitHub", "https://github.com"),
            ("Arch Wiki", "https://wiki.archlinux.org"),
            ("DuckDuckGo", "https://duckduckgo.com"),
        ]

    def _save_bookmarks(self) -> None:
        BOOKMARKS_PATH.write_text(json.dumps(self._bookmarks, indent=2), encoding="utf-8")

    def _rebuild_bookmarks_bar(self) -> None:
        while self.bookmarks_layout.count():
            item = self.bookmarks_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for title, url in self._bookmarks:
            btn = QPushButton(title)
            btn.setObjectName("BookmarkItem")
            btn.clicked.connect(lambda _=False, u=url: self._load_url_in_tab(self.current_tab(), u) if self.current_tab() else None)
            self.bookmarks_layout.addWidget(btn)
        self.bookmarks_layout.addStretch()

    def toggle_bookmarks_bar(self) -> None:
        self._bookmarks_open = not self._bookmarks_open
        if self._bookmarks_open:
            animate_height(self.bookmarks_bar, 0, 36, 200)
        else:
            animate_height(self.bookmarks_bar, 36, 0, 200)

    def toggle_current_bookmark(self) -> None:
        tab = self.current_tab()
        if tab is None:
            return
        url = tab.url().toString()
        title = tab.title() or url
        existing = [b for b in self._bookmarks if b[1] == url]
        if existing:
            self._bookmarks = [b for b in self._bookmarks if b[1] != url]
            self.bookmark_star.setText("☆")
        else:
            self._bookmarks.append((title[:24], url))
            self.bookmark_star.setText("★")
        self._save_bookmarks()
        self._rebuild_bookmarks_bar()

    # ------------------------------------------------------------------ Downloads, Find, DevTools, Zoom
    def _handle_download(self, download: QWebEngineDownloadRequest) -> None:
        downloads_dir = Path.home() / "Downloads"
        downloads_dir.mkdir(parents=True, exist_ok=True)
        filename = download.downloadFileName() or "download.bin"
        target = downloads_dir / filename
        download.setDownloadDirectory(str(downloads_dir))
        download.setDownloadFileName(filename)
        self._last_download_path = target

        self.dl_label.setText(f"Downloading {filename}...")
        self.dl_progress.setValue(0)
        self.dl_open_btn.setEnabled(False)
        animate_height(self.download_drawer, 0, 46, 220)

        def _on_progress(received: int, total: int) -> None:
            if total > 0:
                pct = int((received / total) * 100)
                self.dl_progress.setValue(pct)
                mb_r = received / (1024 * 1024)
                mb_t = total / (1024 * 1024)
                self.dl_label.setText(f"{filename} ({mb_r:.1f} / {mb_t:.1f} MB)")

        def _on_state(state: QWebEngineDownloadRequest.DownloadState) -> None:
            if state == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
                self.dl_progress.setValue(100)
                self.dl_label.setText(f"Downloaded: {filename}")
                self.dl_open_btn.setEnabled(True)

        download.receivedBytesChanged.connect(
            lambda: _on_progress(download.receivedBytes(), download.totalBytes())
        )
        download.stateChanged.connect(_on_state)
        download.accept()

    def _open_last_download(self) -> None:
        if self._last_download_path and self._last_download_path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_download_path)))

    def _toggle_find_bar(self) -> None:
        vis = not self.find_bar.isVisible()
        if vis:
            self.find_bar.setVisible(True)
            animate_height(self.find_bar, 0, 42, 180)
            self.find_input.setFocus()
            self.find_input.selectAll()
        else:
            animate_height(
                self.find_bar, 42, 0, 160, lambda: self.find_bar.setVisible(False)
            )

    def _find_in_page(self, text: str, backward: bool) -> None:
        tab = self.current_tab()
        if tab is not None:
            flags = QWebEnginePage.FindFlag.FindBackward if backward else QWebEnginePage.FindFlag(0)
            tab.findText(text, flags)

    def toggle_devtools(self) -> None:
        tab = self.current_tab()
        if tab is None:
            return
        dev = tab.toggle_devtools()
        if dev is not None and dev.parent() is None:
            self.main_splitter.addWidget(dev)
            dev.show()

    def _adjust_zoom(self, delta: float) -> None:
        tab = self.current_tab()
        if tab is not None:
            tab.setZoomFactor(max(0.25, min(3.0, tab.zoomFactor() + delta)))

    def _reset_zoom(self) -> None:
        tab = self.current_tab()
        if tab is not None:
            tab.setZoomFactor(1.0)

    def toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    # ------------------------------------------------------------------ Event Filter (Middle-click close & Edge resize)
    def eventFilter(self, obj, event) -> bool:
        if obj is self.tab_bar and event.type() == QEvent.Type.MouseButtonRelease:
            if event.button() == Qt.MouseButton.MiddleButton:
                idx = self.tab_bar.tabAt(event.position().toPoint())
                if idx >= 0:
                    self.close_tab(idx)
                    return True
        return super().eventFilter(obj, event)
