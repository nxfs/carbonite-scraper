# Carbonite Phone Scraper

A Python script to scrape phone listings from Carbonite.co.za marketplace.

## Features

- Scrapes phone listings with prices, conditions, locations, and details
- Filters by brand, price range, and condition
- Removes sold/broken items
- Sorts by price or recency
- Caches results for faster testing
- Exports to ASCII table format

## Usage

```bash
# Basic usage
python3 get_phones.py --out phones.txt

# Filter by brand and price
python3 get_phones.py --brand samsung --max-price 5000 --out samsung_phones.txt

# Remove sold/broken items, sort by price
python3 get_phones.py --remove-sold --remove-broken --order-by price --out clean_phones.txt

# Process single listing
python3 get_phones.py --single "https://carbonite.co.za/index.php?threads/..." --out single.txt
```

## Requirements

- Python 3
- BeautifulSoup4 (`sudo apt install python3-bs4`)
- Requests (`sudo apt install python3-requests`)
