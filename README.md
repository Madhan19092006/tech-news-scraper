# Tech News Scraper – Automated Web Scraping & Data Extraction Pipeline

A production-structured Python ETL pipeline that extracts publicly accessible technology news listings from [Hacker News](https://news.ycombinator.com/), validates and normalizes the extracted data, removes duplicates and malformed records, exports clean CSV and JSON datasets, and produces an analytical summary report.

## Project Objective

Build a reliable, ethical, and maintainable automated web scraping pipeline demonstrating:

- Polite HTTP extraction with `requests`, custom `User-Agent`, timeouts, rate limiting, `robots.txt` compliance, and exponential backoff retries.
- Resilient HTML parsing with `BeautifulSoup` that preserves unavailable fields as `null`/blank without fabricating values.
- Strict URL validation, whitespace/date normalization, domain extraction, and deduplication.
- Structured dataset export (`CSV` and `JSON`) and automated analytical reporting.
- Isolated unit tests using `pytest` and mocked HTTP responses (zero live network calls during tests).

## ETL Architecture

```text
+-------------------------------------------------------------------------+
|                               1. EXTRACT                                |
|  config.py + scraper.py                                                 |
|  - Checks target /robots.txt (honors Disallow & Crawl-delay)            |
|  - Sends HTTP GET with custom User-Agent & timeout                      |
|  - Retries 429/5xx/timeouts with exponential backoff & Retry-After      |
|  - Detects anti-bot/CAPTCHA interstitials and stops without bypassing   |
+------------------------------------+------------------------------------+
                                     | Raw HTML pages
                                     v
+-------------------------------------------------------------------------+
|                              2. TRANSFORM                               |
|  parser.py + data_processor.py                                          |
|  - Parses rank, title, URL, domain, points, comments, published_at      |
|  - Resolves relative HN links (e.g., item?id=...)                       |
|  - Validates HTTP(S) URLs and drops missing titles / malformed URLs     |
|  - Normalizes whitespace, domains, integers, and UTC ISO-8601 dates     |
|  - Deduplicates by canonical URL without inventing missing fields       |
+------------------------------------+------------------------------------+
                                     | Cleaned structured records
                                     v
+-------------------------------------------------------------------------+
|                                3. LOAD                                  |
|  data_processor.py + report.py                                          |
|  - output/news_articles.csv                                             |
|  - output/news_articles.json                                            |
|  - output/summary_report.txt                                            |
+-------------------------------------------------------------------------+
```

## Project Structure

```text
tech-news-scraper/
├── scraper.py              # HTTP client, robots.txt compliance, retries, rate limiting
├── parser.py               # BeautifulSoup HTML parser & pagination extractor
├── data_processor.py       # Validation, normalization, deduplication, CSV/JSON writers
├── report.py               # Analytical metrics calculation & text report formatter
├── config.py               # Validated ScraperConfig dataclass and environment defaults
├── main.py                 # CLI entry point orchestrating the ETL pipeline
├── requirements.txt        # Runtime and test dependencies
├── README.md               # Project documentation
├── .gitignore              # Git ignore rules
├── output/
│   ├── news_articles.csv   # Structured CSV dataset
│   ├── news_articles.json  # Structured JSON dataset with metadata
│   └── summary_report.txt  # Human-readable analytical report
└── tests/
    ├── fixtures/
    │   └── sample_hn.html  # Saved HTML fixture for deterministic parser tests
    ├── test_parser.py      # HTML parsing, missing fields, malformed HTML tests
    ├── test_processor.py   # Validation, deduplication, CSV/JSON export tests
    ├── test_report.py      # Analytical metrics & report formatting tests
    └── test_scraper.py     # Mocked retry, HTTP error, robots.txt, challenge tests
```

## Technologies Used

- **Python 3.12+**
- **requests** – HTTP client session management, timeouts, headers, and error handling
- **BeautifulSoup4** – Fault-tolerant HTML parsing
- **pytest** – Automated unit testing framework
- **Python Standard Library** – `urllib.robotparser`, `urllib.parse`, `csv`, `json`, `argparse`, `logging`, `dataclasses`, `datetime`

## Installation Instructions

1. Clone or navigate to the repository:

   ```bash
   cd tech-news-scraper
   ```

2. Create and activate a Python virtual environment:

   - **Windows (PowerShell):**
     ```powershell
     python -m venv .venv
     .\.venv\Scripts\Activate.ps1
     ```
   - **macOS / Linux:**
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```

3. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

## Execution Commands

### Run the ETL Pipeline

Default run (fetches page 1 of `https://news.ycombinator.com/` politely, respecting `robots.txt`):

```bash
python main.py
```

Optional CLI flags:

```bash
python main.py --pages 2 --delay 2.0 --timeout 15 --retries 3 --output-dir output --log-level INFO
```

| Flag | Default | Description |
| --- | --- | --- |
| `--url` | `https://news.ycombinator.com/` | Public starting listing URL |
| `--pages` | `1` | Maximum number of pages to scrape |
| `--delay` | `1.5` | Delay in seconds between page requests (overridden if `robots.txt` specifies a higher `Crawl-delay`) |
| `--timeout` | `10.0` | HTTP request timeout in seconds |
| `--retries` | `3` | Maximum retry attempts for transient failures (`429`, `5xx`, timeouts, connection errors) |
| `--output-dir` | `output` | Output directory for CSV, JSON, and summary report |
| `--log-level` | `INFO` | Logging verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |

### Run Automated Unit Tests

```bash
pytest -v
```

All tests use a local HTML fixture (`tests/fixtures/sample_hn.html`) and mocked HTTP sessions; no real network requests are made.

## Output File Descriptions

| File | Description |
| --- | --- |
| `output/news_articles.csv` | UTF-8 CSV with columns: `rank`, `title`, `url`, `source_domain`, `points`, `comments_count`, `published_at`, `source_page_url`. Missing optional values are left blank (never invented). |
| `output/news_articles.json` | UTF-8 JSON containing a `metadata` object (`generated_at`, `source_url`, `total_articles`) and an `articles` array matching the normalized CSV schema (`null` for missing optional fields). |
| `output/summary_report.txt` | Plain-text analytical report summarizing total articles, unique domains, average points, highest-point article, average comments, domain-wise article counts, execution time, failed requests, and data-cleaning stats. |

## Example Analytical Report

Excerpt from an actual run against `https://news.ycombinator.com/`:

```text
================================================================
TECH NEWS SCRAPER - ANALYTICAL SUMMARY REPORT
================================================================
Generated At (UTC)       : 2026-12-25T17:16:22.921153+00:00

DATASET OVERVIEW
----------------------------------------------------------------
Total Articles Extracted : 30
Unique Domains           : 23
Average Points           : 379.83 (n=29)
Average Comments         : 149.76 (n=29)

HIGHEST-POINT ARTICLE
----------------------------------------------------------------
Title                    : Open-source AI backers are organizing for a Washington fight
Points                   : 1831
Comments                 : 641
Domain                   : semafor.com
Rank                     : 8
URL                      : https://www.semafor.com/article/12/23/2026/open-source-ai-backers-are-organizing-for-a-washington-fight

EXECUTION METRICS
----------------------------------------------------------------
Pages Requested          : 1
Pages Succeeded          : 1
Scraping Execution Time  : 1.7081 seconds
Failed Request Count     : 0
Retries Performed        : 0
Blocked by robots.txt    : No
Challenge Detected       : No

DATA QUALITY & CLEANING
----------------------------------------------------------------
Raw Rows Parsed          : 30
Dropped (Missing Title)  : 0
Dropped (Invalid URL)    : 0
Dropped (Duplicates)     : 0
Valid Records Saved      : 30

DOMAIN-WISE ARTICLE COUNT
----------------------------------------------------------------
  news.ycombinator.com                   5
  twitter.com                            3
  github.com                             2
  calif.io                               1
  ...
  ycombinator.com                        1
================================================================
```

## Responsible Scraping Policy

- Extracts only publicly accessible listing information; never accesses login-protected routes.
- Checks `/robots.txt` prior to scraping and honors both `Disallow` rules and `Crawl-delay`.
- Uses a descriptive custom `User-Agent` header and enforces request rate limiting.
- Stops immediately on `401`/`403` responses or detected CAPTCHA/anti-bot challenges without attempting to bypass them.
- Stores no personal data, credentials, or secrets.
