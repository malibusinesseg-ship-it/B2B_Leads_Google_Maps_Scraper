# Google Maps Lead Scraper 🚀

A powerful, automated B2B lead generation tool built with **Scrapy** and **Playwright**. Effortlessly extract comprehensive business data (names, phone numbers, websites, precise coordinates, and reviews) directly from Google Maps into perfectly formatted Excel sheets, CSV, JSON, and a local SQLite database.

Features built-in infinite scroll handling, smart proxy rotation, and anti-blocking mechanisms to ensure a smooth, hands-free scraping experience.

---

## ⚡ Features

- **Dynamic Page Rendering:** Uses `scrapy-playwright` to seamlessly scroll through JavaScript-heavy Google Maps results feeds.
- **Smart Anti-Blocking:** Built-in `BlockDetectionMiddleware` acts as a circuit breaker with intelligent retries.
- **Proxy & User-Agent Rotation:** Context-level rotation ensures true anonymity across requests.
- **Beautiful Excel Export:** Formatted Excel output with perfectly wrapped text, highlighted URLs, and Left-to-Right orientation.
- **Duplicate Prevention:** Drops duplicate listings automatically and tracks everything in an SQLite database.

---

## 🛠️ Architecture Overview

The tool is built on a robust Scrapy pipeline. It avoids simple HTTP requests and uses full headless Chromium browsers per context because Google Maps results are deeply dynamic.

1. **Infinite Scroll Handling:** The spider explicitly targets the `div[role="feed"]` container, scrolling precisely until it naturally hits the end or reaches your requested `max_results` limit.
2. **Context-Level Proxying:** Proxies are securely mapped to isolated Playwright browser contexts along with rotating User-Agents, Viewports, and Locales.
3. **Data Pipelines:** Extracted items flow through cleaning and validation pipelines before being simultaneously exported to your desired files (Excel/CSV/JSON) and committed to `leads.db`.

---

## 📦 Installation

Requires **Python 3.10+**.

```bash
# 1. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate        # On Windows: .venv\Scripts\activate

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Install the Playwright Chromium binary (one-time download)
playwright install chromium
```

### Configuration

Set up your local credentials and proxies safely (these files are gitignored):

```bash
cp .env.example .env
cp proxies.example.txt proxies.txt
```

Edit `.env` to tune concurrency, delays, or headless mode. Add your rotating or residential proxy credentials to `proxies.txt` (one per line). If left empty, it runs via a direct connection.

---

## 🚀 Usage

All commands run from the project root.

**Single Keyword & Location (Saves to beautifully formatted Excel):**
```bash
scrapy crawl gmaps -a keywords="coffee shops" -a location="Cairo, Egypt" -o output/leads.xlsx
```

**Multiple Keywords:**
```bash
scrapy crawl gmaps -a keywords="dentists,plumbers" -a location="Cairo, Egypt" -o output/leads.csv
```

**Quick Test (Limit Results):**
```bash
scrapy crawl gmaps -a keywords="cafes" -a location="Dubai, UAE" -a max_results=20
```

*Note: Every run automatically syncs the extracted data to `output/leads.db` (SQLite) regardless of your `-o` output flag.*

---

## 📊 Extracted Data Fields

The exported files and database will include the following parsed fields:

- `name`: Business Name
- `category`: Google Maps category
- `phone`: Normalized phone number
- `website`: Business website URL
- `address`: Full address string
- `latitude` / `longitude`: Precise coordinates
- `rating`: Average star rating
- `reviews_count`: Total review count
- `opening_hours`: Formatted business hours
- `search_keyword` / `search_location`: The query parameters used

---

## ⚠️ Legal & Ethical Notice

Automated crawling of Google Maps is subject to Google's Terms of Service. This tool disables `ROBOTSTXT_OBEY` to function. 
- Only collect public business data (names, public phones, addresses).
- Adhere to relevant data-protection laws (GDPR, CCPA, etc.) if your collected leads are tied to identifiable individuals.
- Maintain responsible concurrency settings (default 4) to prevent unnecessary server load and avoid IP bans.

---

## License

MIT License. Feel free to fork, modify, and build upon this project!
