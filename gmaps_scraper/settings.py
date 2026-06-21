"""
Scrapy settings for gmaps_scraper.

Design notes (see README.md for the full explanation):

* Every request is rendered through Playwright (Chromium) because Google
  Maps' results feed and place pages are populated via JavaScript.
* Proxy + User-Agent rotation happen at the *browser context* level
  (PLAYWRIGHT_CONTEXTS below), because Playwright binds proxies to a
  context, not to an individual request the way Scrapy's own
  HttpProxyMiddleware does for plain HTTP requests.
* AutoThrottle + a low CONCURRENT_REQUESTS keep the crawl efficient without
  looking like a denial-of-service attempt.
"""

from __future__ import annotations

import os
import random
from pathlib import Path

from dotenv import load_dotenv

from gmaps_scraper.utils import USER_AGENTS, load_proxies

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

BOT_NAME = "gmaps_scraper"
SPIDER_MODULES = ["gmaps_scraper.spiders"]
NEWSPIDER_MODULE = "gmaps_scraper.spiders"

# --------------------------------------------------------------------------
# Legal / robots.txt
# --------------------------------------------------------------------------
# google.com/robots.txt disallows automated crawling of /maps results. This
# is deliberately set to False so the spider can function at all. Disabling
# it does NOT make scraping compliant with Google's Terms of Service — that
# is a separate question you are responsible for (see README "Legal Notice").
ROBOTSTXT_OBEY = False

# --------------------------------------------------------------------------
# Concurrency / throttling — efficiency without looking abusive
# --------------------------------------------------------------------------
CONCURRENT_REQUESTS = int(os.getenv("CONCURRENT_REQUESTS", 4))
CONCURRENT_REQUESTS_PER_DOMAIN = int(os.getenv("CONCURRENT_REQUESTS_PER_DOMAIN", 4))
DOWNLOAD_DELAY = float(os.getenv("DOWNLOAD_DELAY", 1.5))
RANDOMIZE_DOWNLOAD_DELAY = True

AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = 1.0
AUTOTHROTTLE_MAX_DELAY = 20.0
AUTOTHROTTLE_TARGET_CONCURRENCY = 2.0
AUTOTHROTTLE_DEBUG = False

RETRY_ENABLED = True
RETRY_TIMES = 3
RETRY_HTTP_CODES = [429, 500, 502, 503, 504, 522, 524, 408]

DOWNLOAD_TIMEOUT = 40
COOKIES_ENABLED = False

# --------------------------------------------------------------------------
# Playwright integration
# --------------------------------------------------------------------------
TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"

DOWNLOAD_HANDLERS = {
    "http": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
    "https": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
}

PLAYWRIGHT_BROWSER_TYPE = "chromium"
PLAYWRIGHT_LAUNCH_OPTIONS = {
    "headless": os.getenv("PLAYWRIGHT_HEADLESS", "true").lower() != "false",
    "timeout": 30_000,
    "args": [
        "--disable-blink-features=AutomationControlled",
        "--no-sandbox",
    ],
}
PLAYWRIGHT_DEFAULT_NAVIGATION_TIMEOUT = 30_000
PLAYWRIGHT_MAX_PAGES_PER_CONTEXT = 4


def _build_playwright_contexts() -> dict:
    """Builds one isolated Playwright browser context per proxy.

    Each context gets its own proxy (if any) and its own random User-Agent.
    ProxyContextMiddleware (middlewares.py) then assigns a random context
    name to each new request, which is what actually rotates the egress IP
    and UA — Playwright has no concept of "proxy per request" the way a
    plain `requests`/Scrapy download does.
    """
    contexts = {
        "no_proxy": {
            "user_agent": random.choice(USER_AGENTS),
            "viewport": {"width": 1366, "height": 850},
            "locale": "en-US",
        }
    }

    proxies = load_proxies(BASE_DIR / "proxies.txt")
    for i, proxy in enumerate(proxies):
        contexts[f"ctx_{i}"] = {
            "proxy": proxy,
            "user_agent": random.choice(USER_AGENTS),
            "viewport": {"width": 1366, "height": 850},
            "locale": "en-US",
        }
    return contexts


PLAYWRIGHT_CONTEXTS = _build_playwright_contexts()

# --------------------------------------------------------------------------
# Middlewares
# --------------------------------------------------------------------------
DOWNLOADER_MIDDLEWARES = {
    # Disable the default UA middleware; ours sets a randomized fallback and
    # the real rotation happens via PLAYWRIGHT_CONTEXTS above.
    "scrapy.downloadermiddlewares.useragent.UserAgentMiddleware": None,
    "gmaps_scraper.middlewares.RotateUserAgentMiddleware": 400,
    "gmaps_scraper.middlewares.ProxyContextMiddleware": 410,
    "gmaps_scraper.middlewares.BlockDetectionMiddleware": 420,
}

# --------------------------------------------------------------------------
# Item pipelines
# --------------------------------------------------------------------------
ITEM_PIPELINES = {
    "gmaps_scraper.pipelines.DataCleaningPipeline": 100,
    "gmaps_scraper.pipelines.ValidationPipeline": 200,
    "gmaps_scraper.pipelines.DuplicatesPipeline": 300,
    # "gmaps_scraper.pipelines.SQLitePipeline": 400,
    "gmaps_scraper.pipelines.ExportFormattingPipeline": 900,
    "gmaps_scraper.pipelines.ExcelExportPipeline": 950,
}

SQLITE_DB_PATH = os.getenv("SQLITE_DB_PATH", str(BASE_DIR / "output" / "leads.db"))

# Circuit breaker: stop the crawl after this many consecutive
# blocked/CAPTCHA responses rather than continuing to hammer Google.
MAX_CONSECUTIVE_BLOCKS = int(os.getenv("MAX_CONSECUTIVE_BLOCKS", 5))

# --------------------------------------------------------------------------
# Logging & output
# --------------------------------------------------------------------------
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
LOG_FILE = os.getenv("LOG_FILE") or None

FEEDS = {
    str(BASE_DIR / "output" / "leads.csv"): {
        "format": "csv",
        "overwrite": True,
    },
    str(BASE_DIR / "output" / "leads.json"): {
        "format": "json",
        "overwrite": True,
    },
}

FEED_EXPORT_ENCODING = "utf-8-sig"

REQUEST_FINGERPRINTER_IMPLEMENTATION = "2.7"
TELNETCONSOLE_ENABLED = False
