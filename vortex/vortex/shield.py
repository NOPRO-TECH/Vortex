"""Cyber-Privacy Shield & Tracker Blocker for Vortex Browser."""

from __future__ import annotations

from PySide6.QtCore import QUrl, QUrlQuery, Signal
from PySide6.QtWebEngineCore import QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor

TRACKER_DOMAINS: frozenset[str] = frozenset({
    "doubleclick.net",
    "googlesyndication.com",
    "googleadservices.com",
    "google-analytics.com",
    "googletagmanager.com",
    "googletagservices.com",
    "facebook.net",
    "connect.facebook.net",
    "ads.twitter.com",
    "analytics.twitter.com",
    "ads-api.twitter.com",
    "adnxs.com",
    "adsrvr.org",
    "criteo.com",
    "criteo.net",
    "outbrain.com",
    "taboola.com",
    "scorecardresearch.com",
    "quantserve.com",
    "hotjar.com",
    "mixpanel.com",
    "segment.io",
    "segment.com",
    "amplitude.com",
    "pubmatic.com",
    "rubiconproject.com",
    "openx.net",
    "casalemedia.com",
    "zedo.com",
    "adroll.com",
    "bing.com/bat",
    "bat.bing.com",
    "amazon-adsystem.com",
    "moatads.com",
    "serving-sys.com",
    "chartbeat.com",
    "newrelic.com",
    "nr-data.net",
})

TRACKING_PARAMS: frozenset[str] = frozenset({
    "fbclid",
    "gclid",
    "dclid",
    "gbraid",
    "wbraid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "igshid",
    "yclid",
    "_hsenc",
    "_hsmi",
})


class VortexShieldInterceptor(QWebEngineUrlRequestInterceptor):
    """Intercepts network requests to block trackers and strip tracking parameters."""

    blocked_count_changed = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.enabled: bool = True
        self.blocked_count: int = 0

    def reset_count(self) -> None:
        self.blocked_count = 0
        self.blocked_count_changed.emit(0)

    def _is_tracker_host(self, host: str) -> bool:
        host = host.lower().strip(".")
        if not host:
            return False
        if host in TRACKER_DOMAINS:
            return True
        parts = host.split(".")
        for i in range(1, len(parts) - 1):
            sub = ".".join(parts[i:])
            if sub in TRACKER_DOMAINS:
                return True
        return False

    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:
        if not self.enabled:
            return

        url = info.requestUrl()
        host = url.host()

        # 1. Block known ad & tracker domains
        if self._is_tracker_host(host):
            info.block(True)
            self.blocked_count += 1
            self.blocked_count_changed.emit(self.blocked_count)
            return

        # 2. Strip tracking query parameters (utm_*, fbclid, gclid, etc.)
        if url.hasQuery():
            query = QUrlQuery(url)
            items = query.queryItems()
            cleaned = [
                (k, v)
                for k, v in items
                if not (k.lower().startswith("utm_") or k.lower() in TRACKING_PARAMS)
            ]
            if len(cleaned) != len(items):
                new_query = QUrlQuery()
                for k, v in cleaned:
                    new_query.addQueryItem(k, v)
                clean_url = QUrl(url)
                clean_url.setQuery(new_query)
                info.redirect(clean_url)
                self.blocked_count += 1
                self.blocked_count_changed.emit(self.blocked_count)
