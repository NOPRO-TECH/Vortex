"""QWebEngineView + custom QWebEnginePage for Vortex Browser."""

from __future__ import annotations

from typing import Callable, Optional
from PySide6.QtCore import QUrl, Signal
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView


ZEN_READER_JS = r"""
(function() {
  if (window.__vortexZenActive) {
    window.location.reload();
    return;
  }
  window.__vortexZenActive = true;

  const selectorsToRemove = [
    'header', 'nav', 'footer', 'aside',
    '[role="banner"]', '[role="navigation"]', '[role="complementary"]',
    '.sidebar', '.ad', '.ads', '.advertisement', '.promo', '.cookie-banner',
    '#cookie-banner', '.social-share', '.comments', '#comments'
  ];
  selectorsToRemove.forEach(sel => {
    document.querySelectorAll(sel).forEach(el => el.remove());
  });

  const main = document.querySelector('article, main, [role="main"], .post-content, .article-content') || document.body;
  const contentHTML = main ? main.innerHTML : document.body.innerHTML;
  const title = document.title || 'Zen Reader';

  document.head.innerHTML = `
    <meta charset="utf-8" />
    <title>${title}</title>
    <style>
      :root { --zen-size: 18px; }
      body {
        background: #0d0f17 !important;
        color: #c0caf5 !important;
        font-family: "Inter", "Georgia", serif !important;
        font-size: var(--zen-size) !important;
        line-height: 1.75 !important;
        max-width: 740px !important;
        margin: 48px auto 96px auto !important;
        padding: 0 24px !important;
      }
      h1, h2, h3, h4 { color: #ffffff !important; line-height: 1.3 !important; margin-top: 1.5em !important; }
      a { color: #7aa2f7 !important; text-decoration: none !important; border-bottom: 1px solid rgba(122,162,247,0.35); }
      img, video { max-width: 100% !important; height: auto !important; border-radius: 10px !important; margin: 16px 0 !important; }
      pre, code {
        background: #151823 !important;
        color: #7dcfff !important;
        border-radius: 8px !important;
        padding: 2px 6px !important;
        font-family: "JetBrains Mono", monospace !important;
      }
      pre { padding: 14px !important; overflow-x: auto !important; }
      blockquote {
        border-left: 3px solid #7aa2f7 !important;
        padding-left: 16px !important;
        color: #9aa5ce !important;
        margin: 18px 0 !important;
      }
      #vortex-zen-bar {
        position: fixed; top: 14px; right: 20px; z-index: 99999;
        background: rgba(21, 24, 35, 0.92);
        border: 1px solid rgba(255,255,255,0.1);
        border-radius: 10px; padding: 6px 10px;
        display: flex; gap: 8px; align-items: center;
        font-family: sans-serif; font-size: 12px; color: #c0caf5;
        backdrop-filter: blur(12px);
      }
      #vortex-zen-bar button {
        background: #1e2233; color: #c0caf5; border: 1px solid rgba(255,255,255,0.1);
        border-radius: 6px; padding: 3px 8px; cursor: pointer;
      }
      #vortex-zen-bar button:hover { border-color: #7aa2f7; color: #fff; }
    </style>
  `;

  document.body.innerHTML = `
    <div id="vortex-zen-bar">
      <span>Zen Reader</span>
      <button onclick="document.documentElement.style.setProperty('--zen-size', (parseInt(getComputedStyle(document.documentElement).getPropertyValue('--zen-size')) - 2) + 'px')">A-</button>
      <button onclick="document.documentElement.style.setProperty('--zen-size', (parseInt(getComputedStyle(document.documentElement).getPropertyValue('--zen-size')) + 2) + 'px')">A+</button>
      <button onclick="window.location.reload()">Exit</button>
    </div>
    <h1>${title}</h1>
    <div>${contentHTML}</div>
  `;
})();
"""


ERROR_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Connection Interrupted — Vortex</title>
  <style>
    body {
      background: #f7f8f5;
      color: #2c332b;
      font-family: "Inter", "Segoe UI", sans-serif;
      display: flex;
      align-items: center;
      justify-content: center;
      height: 100vh;
      margin: 0;
    }
    .card {
      background: #ffffff;
      border: 1px solid rgba(0, 0, 0, 0.08);
      border-radius: 14px;
      padding: 36px 42px;
      max-width: 460px;
      text-align: center;
    }
    h1 { font-size: 22px; color: #1f241e; margin: 0 0 10px 0; }
    p { font-size: 14px; color: #6b7468; margin: 0 0 24px 0; word-break: break-all; }
    button {
      background: #5b7a59;
      color: #ffffff;
      border: none;
      border-radius: 8px;
      padding: 10px 22px;
      font-weight: 600;
      font-size: 14px;
      cursor: pointer;
    }
    button:hover { opacity: 0.9; }
  </style>
</head>
<body>
  <div class="card">
    <h1>Connection Interrupted</h1>
    <p>Vortex could not load <strong>{url}</strong>.</p>
    <button onclick="window.location.href='{url}'">Retry</button>
  </div>
</body>
</html>
"""


class VortexWebPage(QWebEnginePage):
    """Custom QWebEnginePage that routes target=_blank and popups to new Vortex tabs."""

    def __init__(
        self,
        profile: QWebEngineProfile,
        create_tab_cb: Callable[[], QWebEnginePage],
        parent=None,
    ) -> None:
        super().__init__(profile, parent)
        self._create_tab_cb = create_tab_cb

    def createWindow(self, _type: QWebEnginePage.WebWindowType) -> QWebEnginePage:
        return self._create_tab_cb()


class VortexBrowserTab(QWebEngineView):
    """Single browser tab wrapping QWebEngineView with Zen Reader & DevTools."""

    new_tab_requested = Signal(object)  # emits callback/placeholder

    def __init__(
        self,
        profile: QWebEngineProfile,
        create_tab_cb: Callable[[], QWebEnginePage],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._profile = profile
        self._last_requested_url: str = ""
        self._showing_error: bool = False
        self.devtools_view: Optional[QWebEngineView] = None

        page = VortexWebPage(profile, create_tab_cb, self)
        self.setPage(page)

        self.urlChanged.connect(self._on_url_changed)
        self.loadFinished.connect(self._on_load_finished)

    def _on_url_changed(self, url: QUrl) -> None:
        s = url.toString()
        if s and not s.startswith("data:"):
            self._last_requested_url = s
            self._showing_error = False

    def _on_load_finished(self, ok: bool) -> None:
        if not ok and not self._showing_error:
            current = self.url().toString()
            if current.startswith("data:") or current.startswith("file:"):
                return
            self._showing_error = True
            target = self._last_requested_url or current or "about:blank"
            safe_url = target.replace("'", "%27").replace("<", "&lt;").replace(">", "&gt;")
            self.setHtml(ERROR_HTML_TEMPLATE.format(url=safe_url), QUrl(target))

    def toggle_zen_reader(self) -> None:
        """Inject Zen Reader Mode JavaScript into the active page."""
        self.page().runJavaScript(ZEN_READER_JS)

    def toggle_devtools(self) -> Optional[QWebEngineView]:
        """Create or toggle the docked DevTools QWebEngineView."""
        if self.devtools_view is None:
            self.devtools_view = QWebEngineView()
            dev_page = QWebEnginePage(self._profile, self.devtools_view)
            self.devtools_view.setPage(dev_page)
            self.page().setDevToolsPage(dev_page)
            return self.devtools_view
        visible = not self.devtools_view.isVisible()
        self.devtools_view.setVisible(visible)
        return self.devtools_view
