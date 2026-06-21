import scrapy


class GoogleMapsLeadItem(scrapy.Item):
    """A single B2B lead scraped from a Google Maps place page."""

    # Core identity
    name = scrapy.Field()
    category = scrapy.Field()

    # Contact information
    phone = scrapy.Field()
    website = scrapy.Field()
    email = scrapy.Field()  # left for an optional enrichment pipeline/spider

    # Location
    address = scrapy.Field()
    latitude = scrapy.Field()
    longitude = scrapy.Field()

    # Reputation signals
    rating = scrapy.Field()
    reviews_count = scrapy.Field()
    price_level = scrapy.Field()

    # Operational
    opening_hours = scrapy.Field()

    # Source / traceability — always keep the source URL and the query that
    # produced this lead, both for dedup and for auditing data provenance.
    place_url = scrapy.Field()
    search_keyword = scrapy.Field()
    search_location = scrapy.Field()
    scraped_at = scrapy.Field()
