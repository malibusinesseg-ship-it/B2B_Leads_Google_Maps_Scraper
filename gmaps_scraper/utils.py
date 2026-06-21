"""Small, dependency-free helpers shared by settings/middlewares/pipelines."""

from __future__ import annotations

import re
from pathlib import Path

# A short pool of realistic, current-ish desktop user agents. Rotated per
# Playwright browser context (see settings.PLAYWRIGHT_CONTEXTS) since that's
# the level at which Playwright actually lets you control the UA.
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 "
    "Firefox/125.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.4 Safari/605.1.15",
]

_PROXY_LINE_RE = re.compile(
    r"^(?:(?P<scheme>\w+)://)?"
    r"(?:(?P<user>[^:@]+):(?P<pwd>[^:@]+)@)?"
    r"(?P<host>[^:@]+):(?P<port>\d+)$"
)


def load_proxies(path: Path) -> list[dict]:
    """Parses proxies.txt into Playwright-compatible proxy dicts.

    Each line may be `host:port`, `scheme://host:port`, or
    `scheme://user:pass@host:port`. Returns [] if the file is missing or
    empty, in which case the spider runs through a single direct context.
    """
    proxies: list[dict] = []
    if not path.exists():
        return proxies

    with open(path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            proxies.append(_parse_proxy_line(line))
    return proxies


def _parse_proxy_line(line: str) -> dict:
    match = _PROXY_LINE_RE.match(line)
    if not match:
        raise ValueError(f"Invalid proxy line in proxies.txt: '{line}'")

    parts = match.groupdict()
    scheme = parts["scheme"] or "http"
    proxy = {"server": f"{scheme}://{parts['host']}:{parts['port']}"}
    if parts["user"] and parts["pwd"]:
        proxy["username"] = parts["user"]
        proxy["password"] = parts["pwd"]
    return proxy


def normalize_phone(raw: str | None) -> str | None:
    """Strips everything except digits and a leading '+'."""
    if not raw:
        return None
    cleaned = re.sub(r"[^\d+]", "", raw)
    return cleaned or None


def normalize_website(raw: str | None) -> str | None:
    """Trims whitespace and strips common UTM tracking params."""
    if not raw:
        return None
    raw = raw.strip()

    if "?" not in raw:
        return raw

    base, _, query = raw.partition("?")
    kept_params = [
        param
        for param in query.split("&")
        if param and not re.match(r"^utm_[a-zA-Z]+=", param)
    ]
    return f"{base}?{'&'.join(kept_params)}" if kept_params else base


def extract_coordinates(url: str) -> tuple[float | None, float | None]:
    """Pulls lat/lng out of a Google Maps place URL, e.g. .../@30.05,31.23,15z/..."""
    match = re.search(r"@(-?\d+\.\d+),(-?\d+\.\d+)", url)
    if match:
        return float(match.group(1)), float(match.group(2))
    return None, None
