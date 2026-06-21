"""
Downloader middlewares for gmaps_scraper.

Three concerns, three middlewares:

1. RotateUserAgentMiddleware  — fallback UA header for any non-Playwright
   request (Playwright requests get their UA from PLAYWRIGHT_CONTEXTS).
2. ProxyContextMiddleware      — picks a random pre-built Playwright browser
   context (and therefore a random proxy) for every Playwright request.
3. BlockDetectionMiddleware    — recognizes Google "unusual traffic" / CAPTCHA
   pages, retries on a different context, and trips a circuit breaker if
   blocks keep happening.
"""

from __future__ import annotations

import logging
import random

from scrapy import signals
from scrapy.exceptions import CloseSpider, IgnoreRequest

from .utils import USER_AGENTS

logger = logging.getLogger(__name__)


class RotateUserAgentMiddleware:
    """Sets a random User-Agent header as a fallback for plain requests."""

    def process_request(self, request, spider):
        request.headers.setdefault("User-Agent", random.choice(USER_AGENTS))


class ProxyContextMiddleware:
    """Rotates Playwright browser contexts (= proxies) across requests.

    Playwright binds a proxy to a browser *context*, not to a single
    request. settings.py pre-builds one context per configured proxy
    (`PLAYWRIGHT_CONTEXTS`); this middleware just picks one at random for
    every Playwright request that hasn't already been pinned to a specific
    context (e.g. by BlockDetectionMiddleware forcing a retry elsewhere).
    """

    def __init__(self, contexts: dict):
        self.context_names = list(contexts.keys()) or ["no_proxy"]

    @classmethod
    def from_crawler(cls, crawler):
        contexts = crawler.settings.getdict("PLAYWRIGHT_CONTEXTS") or {"no_proxy": {}}
        return cls(contexts)

    def process_request(self, request, spider):
        if not request.meta.get("playwright"):
            return
        if "playwright_context" not in request.meta:
            request.meta["playwright_context"] = random.choice(self.context_names)


class BlockDetectionMiddleware:
    """Detects Google Maps soft-blocks / CAPTCHA responses and reacts.

    * On a suspected block: retries the same URL on a *different* Playwright
      context (new proxy + UA), up to 3 times, then drops the request.
    * If MAX_CONSECUTIVE_BLOCKS blocks happen back-to-back across requests,
      the whole crawl is stopped via CloseSpider rather than continuing to
      hammer an IP/proxy pool that's clearly burned.
    """

    BLOCK_MARKERS = (
        "unusual traffic",
        "/sorry/index",
        "detected unusual traffic from your computer network",
        "our systems have detected",
        "captcha",
    )

    def __init__(self, max_consecutive_blocks: int):
        self.max_consecutive_blocks = max_consecutive_blocks
        self.consecutive_blocks = 0

    @classmethod
    def from_crawler(cls, crawler):
        mw = cls(crawler.settings.getint("MAX_CONSECUTIVE_BLOCKS", 5))
        crawler.signals.connect(mw.spider_opened, signal=signals.spider_opened)
        return mw

    def spider_opened(self, spider):
        # Bind to the spider's own logger so block warnings show up in the
        # same log stream/file as everything else.
        self.logger = spider.logger

    def process_response(self, request, response, spider):
        body_sample = response.text[:5000].lower() if hasattr(response, "text") else ""
        is_blocked = response.status in (429, 503) or any(
            marker in body_sample for marker in self.BLOCK_MARKERS
        )

        if not is_blocked:
            self.consecutive_blocks = 0
            return response

        self.consecutive_blocks += 1
        self.logger.warning(
            "Possible block/CAPTCHA on %s (consecutive blocks=%d)",
            request.url,
            self.consecutive_blocks,
        )

        if self.consecutive_blocks >= self.max_consecutive_blocks:
            raise CloseSpider(
                "Too many consecutive blocks detected — stopping the crawl "
                "to avoid escalating it further. Add/rotate proxies, slow "
                "down (lower CONCURRENT_REQUESTS / raise DOWNLOAD_DELAY), "
                "and try again later."
            )

        retries = request.meta.get("block_retries", 0)
        if retries >= 3:
            raise IgnoreRequest(f"Dropping {request.url} after repeated blocks")

        retry_request = request.copy()
        retry_request.meta["block_retries"] = retries + 1
        retry_request.meta.pop("playwright_context", None)  # force new proxy/UA
        retry_request.dont_filter = True
        return retry_request
