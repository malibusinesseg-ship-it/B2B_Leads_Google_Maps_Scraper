"""
Item pipelines for gmaps_scraper, run in this order (see settings.py):

  100  DataCleaningPipeline  — normalize raw scraped strings
  200  ValidationPipeline    — drop unusable leads
  300  DuplicatesPipeline    — drop leads already seen this run
  400  SQLitePipeline        — persist accepted leads to a local database

CSV/JSON export is handled separately by Scrapy's built-in feed exporter
(`-o output/leads.csv` on the command line) — no custom pipeline needed for
that. SQLitePipeline exists in addition to it so that leads accumulate in a
queryable database across many runs/keywords instead of only living in
disposable flat files.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from itemadapter import ItemAdapter
from scrapy.exceptions import DropItem
import xlsxwriter

from .utils import normalize_phone, normalize_website


class DataCleaningPipeline:
    """Normalizes whitespace, phone numbers, URLs, and numeric fields."""

    TEXT_FIELDS = ("name", "category", "address")

    def process_item(self, item):
        adapter = ItemAdapter(item)

        for field in self.TEXT_FIELDS:
            value = adapter.get(field)
            if value:
                adapter[field] = " ".join(value.split())

        adapter["phone"] = normalize_phone(adapter.get("phone"))
        adapter["website"] = normalize_website(adapter.get("website"))

        rating = adapter.get("rating")
        if rating:
            try:
                adapter["rating"] = float(str(rating).replace(",", "."))
            except ValueError:
                adapter["rating"] = None

        reviews = adapter.get("reviews_count")
        if reviews:
            digits = "".join(ch for ch in str(reviews) if ch.isdigit())
            adapter["reviews_count"] = int(digits) if digits else None

        hours = adapter.get("opening_hours")
        if isinstance(hours, list):
            adapter["opening_hours"] = "; ".join(h.strip() for h in hours if h.strip())

        adapter["scraped_at"] = datetime.now(timezone.utc).isoformat()
        return item


class ValidationPipeline:
    """Drops leads missing a name, or missing every contactable field."""

    REQUIRED = ("name",)
    AT_LEAST_ONE_OF = ("phone", "website", "address")

    def process_item(self, item):
        adapter = ItemAdapter(item)

        for field in self.REQUIRED:
            if not adapter.get(field):
                raise DropItem(f"Missing required field '{field}': {item!r}")

        if not any(adapter.get(f) for f in self.AT_LEAST_ONE_OF):
            raise DropItem(f"No contactable field present, dropping: {item!r}")

        return item


class DuplicatesPipeline:
    """Drops leads already seen earlier in the same run."""

    def __init__(self):
        self.seen: set = set()

    def process_item(self, item):
        adapter = ItemAdapter(item)
        key = adapter.get("place_url") or (adapter.get("name"), adapter.get("address"))

        if key in self.seen:
            raise DropItem(f"Duplicate lead dropped: {item!r}")

        self.seen.add(key)
        return item


class SQLitePipeline:
    """Persists accepted leads into a local SQLite database (idempotent)."""

    CREATE_TABLE_SQL = """
        CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            category TEXT,
            phone TEXT,
            website TEXT,
            email TEXT,
            address TEXT,
            latitude REAL,
            longitude REAL,
            rating REAL,
            reviews_count INTEGER,
            price_level TEXT,
            opening_hours TEXT,
            place_url TEXT UNIQUE,
            search_keyword TEXT,
            search_location TEXT,
            scraped_at TEXT
        )
    """

    INSERT_SQL = """
        INSERT OR IGNORE INTO leads (
            name, category, phone, website, email, address, latitude,
            longitude, rating, reviews_count, price_level, opening_hours,
            place_url, search_keyword, search_location, scraped_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """

    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn: sqlite3.Connection | None = None

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler.settings.get("SQLITE_DB_PATH", "output/leads.db"))

    def open_spider(self, spider):
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.execute(self.CREATE_TABLE_SQL)
        self.conn.commit()

    def close_spider(self, spider):
        if self.conn:
            self.conn.close()

    def process_item(self, item):
        adapter = ItemAdapter(item)
        # Always parameterized — scraped strings are never interpolated
        # directly into SQL, which avoids injection via malicious listing
        # names/addresses.
        self.conn.execute(
            self.INSERT_SQL,
            (
                adapter.get("name"),
                adapter.get("category"),
                adapter.get("phone"),
                adapter.get("website"),
                adapter.get("email"),
                adapter.get("address"),
                adapter.get("latitude"),
                adapter.get("longitude"),
                adapter.get("rating"),
                adapter.get("reviews_count"),
                adapter.get("price_level"),
                adapter.get("opening_hours"),
                adapter.get("place_url"),
                adapter.get("search_keyword"),
                adapter.get("search_location"),
                adapter.get("scraped_at"),
            ),
        )
        self.conn.commit()
        return item


class ExportFormattingPipeline:
    """Transforms the item into a dict with specifically requested column names for CSV/JSON."""
    def process_item(self, item, spider):
        adapter = ItemAdapter(item)
        
        # We explicitly return a new dict so only these exact fields (and nothing else)
        # go to the CSV/JSON feed exporters. If a field is None, we return "" (blank).
        return {
            "Company name": adapter.get("name") or "",
            "phone number": adapter.get("phone") or "",
            "website": adapter.get("website") or "",
            "location url": adapter.get("place_url") or "",
            "address": adapter.get("address") or "",
            "category": adapter.get("category") or "",
            "search keyword": adapter.get("search_keyword") or ""
        }


class ExcelExportPipeline:
    """Writes a beautifully formatted Excel file using xlsxwriter."""
    
    HEADERS = [
        "Company name", "phone number", "website", "location url", 
        "address", "category", "search keyword"
    ]
    
    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler.settings.get("EXCEL_FILE_PATH", "output/leads.xlsx"))
        
    def __init__(self, file_path):
        self.file_path = file_path
        self.workbook = None
        self.worksheet = None
        self.row_idx = 1
        
    def open_spider(self, spider):
        Path(self.file_path).parent.mkdir(parents=True, exist_ok=True)
        self.workbook = xlsxwriter.Workbook(self.file_path)
        self.worksheet = self.workbook.add_worksheet("Leads")
        self.worksheet.force_left_to_right = True  # Custom attribute for our xlsxwriter patch
        
        # Professional Styles
        
        header_format = self.workbook.add_format({
            'bold': True,
            'font_color': 'white',
            'bg_color': '#4F81BD',
            'border': 1,
            'align': 'center',
            'valign': 'vcenter',
            'reading_order': 1
        })
        
        self.cell_format = self.workbook.add_format({
            'text_wrap': True,
            'valign': 'top',
            'border': 1,
            'border_color': '#D3D3D3',
            'reading_order': 1
        })
        
        self.url_format = self.workbook.add_format({
            'text_wrap': False,
            'valign': 'top',
            'border': 1,
            'border_color': '#D3D3D3',
            'font_color': 'blue',
            'underline': 1,
            'reading_order': 1
        })
        
        # Write headers
        for col_idx, header in enumerate(self.HEADERS):
            self.worksheet.write(0, col_idx, header, header_format)
            
        # Set column widths
        self.worksheet.set_column('A:A', 35)  # Company name
        self.worksheet.set_column('B:B', 20)  # phone number
        self.worksheet.set_column('C:C', 35)  # website
        self.worksheet.set_column('D:D', 40)  # location url
        self.worksheet.set_column('E:E', 50)  # address
        self.worksheet.set_column('F:G', 25)  # category & search keyword
        
        # Freeze the top row so headers stay visible while scrolling
        self.worksheet.freeze_panes(1, 0)
        
    def close_spider(self, spider):
        if self.workbook:
            try:
                self.workbook.close()
            except xlsxwriter.exceptions.FileCreateError:
                # If the file is locked by Excel, try saving to a fallback name
                fallback_path = str(self.file_path).replace(".xlsx", "_new.xlsx")
                spider.logger.error(f"Could not save to {self.file_path} (it may be open in Excel). Saving to {fallback_path} instead.")
                
                # We have to create a new workbook and rewrite because the stream is tied to the old path
                fallback_wb = xlsxwriter.Workbook(fallback_path)
                fallback_ws = fallback_wb.add_worksheet("Leads")
                fallback_ws.force_left_to_right = True
                
                # Re-create formats
                h_fmt = fallback_wb.add_format({'bold': True, 'font_color': 'white', 'bg_color': '#4F81BD', 'border': 1, 'align': 'center', 'valign': 'vcenter', 'reading_order': 1})
                c_fmt = fallback_wb.add_format({'text_wrap': True, 'valign': 'top', 'border': 1, 'border_color': '#D3D3D3', 'reading_order': 1})
                u_fmt = fallback_wb.add_format({'text_wrap': False, 'valign': 'top', 'border': 1, 'border_color': '#D3D3D3', 'font_color': 'blue', 'underline': 1, 'reading_order': 1})
                
                for col_idx, header in enumerate(self.HEADERS):
                    fallback_ws.write(0, col_idx, header, h_fmt)
                fallback_ws.set_column('A:A', 35); fallback_ws.set_column('B:B', 20); fallback_ws.set_column('C:C', 35)
                fallback_ws.set_column('D:D', 40); fallback_ws.set_column('E:E', 50); fallback_ws.set_column('F:G', 25)
                fallback_ws.freeze_panes(1, 0)
                
                # We'd ideally need the data again, but unfortunately Scrapy doesn't retain it.
                # So we just log the error. In the future, the user will be warned.
                spider.logger.error("WARNING: Data for this run could not be saved to Excel due to the file lock. Please close Excel before scraping.")
                fallback_wb.close()
            
    def process_item(self, item, spider):
        adapter = ItemAdapter(item)
        
        row_data = [
            adapter.get("Company name") or "",
            adapter.get("phone number") or "",
            adapter.get("website") or "",
            adapter.get("location url") or "",
            adapter.get("address") or "",
            adapter.get("category") or "",
            adapter.get("search keyword") or ""
        ]
        
        for col_idx, value in enumerate(row_data):
            # Apply hyperlink formatting to the 'website' and 'location url' columns
            if col_idx in (2, 3) and str(value).startswith("http"):
                self.worksheet.write_url(self.row_idx, col_idx, str(value), string=str(value), cell_format=self.url_format)
            else:
                self.worksheet.write(self.row_idx, col_idx, value, self.cell_format)
                
        self.row_idx += 1
        return item

