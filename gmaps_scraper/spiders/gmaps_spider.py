"""
Google Maps lead-generation spider.

Flow
----
1. start_requests() builds one search URL per (keyword, location) pair and
   opens it through Playwright (Maps' results feed is JS-rendered).
2. parse_search_results() drives the infinite-scroll results panel: it
   repeatedly scrolls `div[role="feed"]` and waits, stopping when the feed's
   scrollHeight stops growing (a few rounds in a row) or `max_results` link
   have been collected — then collects every listing link on the page.
3. Each listing link becomes its own Playwright request; parse_place()
   extracts the structured fields into a GoogleMapsLeadItem.

A note on selectors: Google changes Maps' internal CSS class names
periodically without notice. The selectors below (e.g. `a.hfpxzc`,
`div.F7nice`) are accurate as of recent Maps versions, but if the spider
suddenly returns mostly-empty items, open Chrome DevTools on a live Maps
page and update the selectors in `parse_place` / `FEED_SELECTOR` /
`RESULT_LINK_SELECTOR` accordingly — see README.md > Troubleshooting.
"""

from __future__ import annotations

import csv
import random
from urllib.parse import quote

import scrapy
from scrapy.selector import Selector
from scrapy_playwright.page import PageMethod

from ..items import GoogleMapsLeadItem
from ..utils import extract_coordinates


class GmapsSpider(scrapy.Spider):
    name = "gmaps"
    allowed_domains = ["google.com"]

    FEED_SELECTOR = 'div[role="feed"]'
    RESULT_LINK_SELECTOR = "a.hfpxzc::attr(href)"

    def __init__(
        self,
        keywords=None,
        location=None,
        input_file=None,
        max_results=None,
        max_scrolls=40,
        *args,
        **kwargs,
    ):
        """
        Spider arguments (pass with -a name=value):

        keywords      Comma-separated search terms, e.g. "dentists,plumbers"
        location      Location appended to every keyword, e.g. "Cairo, Egypt"
        input_file    Path to a CSV with columns `keyword,location`, for many
                       combinations in one run. Combines with keywords/location
                       if both are given.
        max_results   Cap on how many listings to scrape per search query.
                       Omit for "as many as the feed will give up".
        max_scrolls   Hard ceiling on scroll iterations per query (default 40),
                       as a safety net against an endlessly growing feed.
        """
        super().__init__(*args, **kwargs)
        self.queries = self._build_queries(keywords, location, input_file)
        self.max_results = int(max_results) if max_results else None
        self.max_scrolls = int(max_scrolls)
        import logging
        logging.getLogger(__name__).info(f"INIT CALLED! Queries: {self.queries}")

    # ------------------------------------------------------------------ #
    # Query construction
    # ------------------------------------------------------------------ #
    def _build_queries(self, keywords, location, input_file) -> list[tuple[str, str]]:
        queries: list[tuple[str, str]] = []

        if input_file:
            with open(input_file, newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    kw = (row.get("keyword") or "").strip()
                    loc = (row.get("location") or "").strip()
                    if kw:
                        queries.append((kw, loc))

        if keywords:
            loc = (location or "").strip()
            queries.extend(
                (kw.strip(), loc) for kw in keywords.split(",") if kw.strip()
            )

        if not queries:
            raise ValueError(
                "No queries provided. Pass -a keywords=... -a location=... "
                "and/or -a input_file=queries.csv"
            )
        return queries

    # ------------------------------------------------------------------ #
    # Entry point — one request per search query
    async def start(self):
        self.logger.info(f"START CALLED! Queries: {self.queries}")
        for keyword, location in self.queries:
            search_term = f"{keyword} in {location}" if location else keyword
            url = f"https://www.google.com/maps/search/{quote(search_term)}/"

            yield scrapy.Request(
                url=url,
                callback=self.parse_search_results,
                errback=self.errback_close_page,
                meta={
                    "playwright": True,
                    "playwright_include_page": True,
                    "playwright_page_methods": [
                        PageMethod("wait_for_selector", self.FEED_SELECTOR, timeout=15000),
                    ],
                    "search_keyword": keyword,
                    "search_location": location,
                },
            )

    # ------------------------------------------------------------------ #
    # Infinite-scroll handling on the results feed
    # ------------------------------------------------------------------ #
    async def parse_search_results(self, response):
        page = response.meta["playwright_page"]
        search_keyword = response.meta["search_keyword"]
        search_location = response.meta["search_location"]

        try:
            previous_height = 0
            stale_rounds = 0

            for _ in range(self.max_scrolls):
                if stale_rounds >= 3:
                    break  # feed stopped growing for 3 rounds straight => done

                await page.evaluate(
                    """(sel) => {
                        const feed = document.querySelector(sel);
                        if (feed) feed.scrollBy(0, feed.scrollHeight);
                    }""",
                    self.FEED_SELECTOR,
                )
                # Randomized pause so scrolling doesn't look perfectly mechanical.
                await page.wait_for_timeout(random.randint(1200, 2600))

                current_height = await page.evaluate(
                    """(sel) => {
                        const feed = document.querySelector(sel);
                        return feed ? feed.scrollHeight : 0;
                    }""",
                    self.FEED_SELECTOR,
                )

                stale_rounds = stale_rounds + 1 if current_height == previous_height else 0
                previous_height = current_height

                if self.max_results:
                    link_count = await page.eval_on_selector_all(
                        "a.hfpxzc", "els => els.length"
                    )
                    if link_count >= self.max_results:
                        break

            html = await page.content()
        finally:
            await page.close()

        selector = Selector(text=html)
        links = list(dict.fromkeys(selector.css(self.RESULT_LINK_SELECTOR).getall()))

        if self.max_results:
            links = links[: self.max_results]

        self.logger.info(
            "Collected %d listing link(s) for '%s' in '%s'",
            len(links),
            search_keyword,
            search_location or "(no location)",
        )

        for link in links:
            yield scrapy.Request(
                url=link,
                callback=self.parse_place,
                errback=self.errback_close_page,
                meta={
                    "playwright": True,
                    "playwright_include_page": True,
                    "playwright_page_methods": [
                        PageMethod("wait_for_selector", "h1", timeout=15000),
                    ],
                    "search_keyword": search_keyword,
                    "search_location": search_location,
                },
            )

    # ------------------------------------------------------------------ #
    # Individual place page parsing
    # ------------------------------------------------------------------ #
    async def parse_place(self, response):
        page = response.meta["playwright_page"]
        await page.close()

        item = GoogleMapsLeadItem()
        item["name"] = response.css("h1 ::text").get()
        item["category"] = response.css('button[jsaction*="category"] ::text').get()
        address_texts = response.css('button[data-item-id="address"] div.fontBodyMedium ::text').getall()
        item["address"] = "".join(address_texts).strip() if address_texts else None
        
        phone_texts = response.css('button[data-item-id^="phone"] div.fontBodyMedium ::text').getall()
        item["phone"] = "".join(phone_texts).strip() if phone_texts else None
        
        item["website"] = response.css('a[data-item-id="authority"]::attr(href)').get()
        item["rating"] = response.css('div.F7nice span[aria-hidden="true"]::text').get()
        item["reviews_count"] = response.css(
            'div.F7nice span[aria-label*="review"]::text'
        ).get()
        item["price_level"] = response.css('span[aria-label*="Price"]::text').get()
        item["opening_hours"] = response.css(
            'div[aria-label*="hours"] table tr ::text'
        ).getall()

        lat, lng = extract_coordinates(response.url)
        item["latitude"] = lat
        item["longitude"] = lng

        item["place_url"] = response.url
        item["search_keyword"] = response.meta["search_keyword"]
        item["search_location"] = response.meta["search_location"]

        yield item

    # ------------------------------------------------------------------ #
    # Always close Playwright pages, even when a request fails
    # ------------------------------------------------------------------ #
    async def errback_close_page(self, failure):
        page = failure.request.meta.get("playwright_page")
        if page:
            await page.close()
        self.logger.error("Request failed: %s", failure)
