#!/usr/bin/env python3
import re
import requests
from bs4 import BeautifulSoup
import time
import json
import sys
import argparse
import os
import hashlib

def get_cached_content(url, headers, cache_timeout=3600):
    """Get content with 1-hour cache"""
    cache_dir = "cache"
    os.makedirs(cache_dir, exist_ok=True)
    
    # Create cache filename from URL hash
    url_hash = hashlib.md5(url.encode()).hexdigest()
    cache_file = os.path.join(cache_dir, f"{url_hash}.html")
    
    # Check if cache exists and is fresh
    if os.path.exists(cache_file):
        cache_age = time.time() - os.path.getmtime(cache_file)
        if cache_age < cache_timeout:
            print(f"Using cached data for {url}")
            with open(cache_file, 'r', encoding='utf-8') as f:
                return f.read()
    
    # Fetch fresh content
    print(f"Fetching fresh data from {url}")
    response = requests.get(url, headers=headers)
    content = response.text
    
    # Save to cache
    with open(cache_file, 'w', encoding='utf-8') as f:
        f.write(content)
    
    return content

def get_phone_listings(max_pages=10):
    headers = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36'}
    
    thread_links = []
    seen_links = set()
    
    # Get multiple pages
    for page in range(1, max_pages + 1):
        if page == 1:
            page_url = "https://carbonite.co.za/index.php?forums/phones.28"
        else:
            page_url = f"https://carbonite.co.za/index.php?forums/phones.28/page-{page}"
        
        content = get_cached_content(page_url, headers)
        soup = BeautifulSoup(content, 'html.parser')
        
        # Find thread links in order (excluding /latest and /preview)
        page_links = []
        for link in soup.find_all('a', href=True):
            href = link.get('href')
            if href and 'threads/' in href and not href.endswith('/latest') and not href.endswith('/preview') and not '/post-' in href:
                full_url = f"https://carbonite.co.za{href}" if href.startswith('/') else href
                if full_url not in seen_links:
                    thread_links.append(full_url)
                    seen_links.add(full_url)
                    page_links.append(full_url)
        
        # If no new links found, we've reached the end
        if not page_links:
            break
    
    phones = []
    for i, url in enumerate(thread_links):
        try:
            print(f"Processing {i+1}/{len(thread_links)}: {url.split('/')[-2]}")
            content = get_cached_content(url, headers)
            soup = BeautifulSoup(content, 'html.parser')
            
            phone = extract_phone_details(soup, url)
            if phone:
                phones.append(phone)
            else:
                print(f"Removing {url.split('/')[-2]}: failed to extract details")
            
            time.sleep(0.1)  # Reduced since we're using cache
        except Exception as e:
            print(f"Error processing {url}: {e}")
            continue
    
    return phones

def extract_phone_details(soup, url):
    try:
        # Get title
        title_elem = soup.find('h1', class_='p-title-value')
        if not title_elem:
            return None
        
        original_title = title_elem.get_text().strip()
        title = original_title
        # Remove all prefixes (handle both regular space and non-breaking space)
        prefixes = ['[For Sale] ', '[For Sale]\xa0', '[Wanted] ', '[Wanted]\xa0', 
                   '[Trade] ', '[Trade]\xa0', '[Reseller] ', '[Reseller]\xa0', 
                   '[Sale/Trade] ', '[Sale/Trade]\xa0', '[Read Conditions] ', '[Read Conditions]\xa0',
                   'LATEST - ', 'LATEST -\xa0']
        for prefix in prefixes:
            title = title.replace(prefix, '')
        
        # Remove suffixes
        suffixes = [' For Sale', ' for sale', '\xa0For Sale', '\xa0for sale']
        for suffix in suffixes:
            title = title.replace(suffix, '')
        
        # Remove year prefixes (2018-2025)
        import re
        title = re.sub(r'^(20[1-2][0-9])\s+', '', title)
        
        # Remove everything before brand keywords
        brands = ['Samsung', 'iPhone', 'Apple', 'Huawei', 'Xiaomi', 'OnePlus', 'Oppo', 'Vivo', 'Google', 'Motorola', 'Nokia', 'Sony', 'LG', 'Honor', 'Realme', 'Nothing']
        for brand in brands:
            if brand.lower() in title.lower():
                # Find the position of the brand and keep everything from there
                brand_pos = title.lower().find(brand.lower())
                if brand_pos > 0:
                    title = title[brand_pos:]
                # Standardize brand capitalization
                title = re.sub(re.escape(brand), brand, title, flags=re.IGNORECASE)
                break
        
        # Get description/details from bbWrapper
        content_elem = soup.find('div', class_='bbWrapper')
        if not content_elem:
            return None
        
        content = content_elem.get_text().strip()
        
        # Parse details into dictionary
        details = {}
        for line in content.split('\n'):
            if ':' in line and len(line.split(':', 1)) == 2:
                key, value = line.split(':', 1)
                key = key.strip()
                value = value.strip()
                # Skip safety guide and other boilerplate
                if key and value and 'For your and my protection' not in line and 'FYI' not in key:
                    details[key] = value
        
        # Extract price - look for various formats
        price = None
        # Try different price patterns
        price_patterns = [
            r'<dt>Price</dt>.*?<dd>(\d+(?:[\s,]\d+)*)</dd>',  # HTML price field (most reliable)
            r'Price:\s*R\s*(\d+(?:[\s,]\d+)*)',  # Price: R7 999 or Price: R7,999
            r'Price:\s*(\d+(?:[\s,]\d+)*)',  # Price: 2000 (no R symbol)
            r'R\s*(\d+(?:[\s,]\d+)*)',  # R7 999 or R7,999
            r'R\s*(\d+)k',  # R20k format
            r'(\d+(?:[\s,]\d+)*)\s*rand',  # 7999 rand
        ]
        
        # Try to extract price from full HTML first, then from text content
        full_html = str(soup)
        for pattern in price_patterns:
            match = re.search(pattern, full_html, re.IGNORECASE | re.DOTALL)
            if match:
                price_str = match.group(1).replace(' ', '').replace(',', '')
                try:
                    price = int(price_str)
                    # Handle 'k' notation
                    if 'k' in pattern:
                        price *= 1000
                    if price > 50:  # Filter out obvious parsing errors
                        break
                except ValueError:
                    continue
        
        # If no price found in HTML, try text content
        if price is None:
            for pattern in price_patterns:
                match = re.search(pattern, content, re.IGNORECASE | re.DOTALL)
                if match:
                    price_str = match.group(1).replace(' ', '').replace(',', '')
                    try:
                        price = int(price_str)
                        # Handle 'k' notation
                        if 'k' in pattern:
                            price *= 1000
                        if price > 50:  # Filter out obvious parsing errors
                            break
                    except ValueError:
                        continue
        
        # Extract condition from HTML structure first, then fall back to text
        condition = 'Unknown'
        condition_match = re.search(r'data-field="condition".*?<li>([^<]+)</li>', full_html, re.IGNORECASE | re.DOTALL)
        if condition_match:
            condition = condition_match.group(1).strip()
        else:
            condition = details.get('Condition', 'Unknown')
        
        # Extract age
        age = details.get('Age', 'Unknown')
        
        # Extract location
        location = details.get('Location', 'Unknown')
        
        # Check if sold
        is_sold = 'sold' in content.lower() or 'closed' in content.lower() or 'sold' in original_title.lower()
        
        # Check last message from seller for "sold"
        last_messages = soup.find_all('div', class_='message-content')
        if last_messages:
            last_message_text = last_messages[-1].get_text().strip().lower()
            if last_message_text.startswith('sold'):
                is_sold = True
        
        # Extract listing date
        listing_date = 'Unknown'
        date_elem = soup.find('time')
        if date_elem and date_elem.get('datetime'):
            listing_date = date_elem.get('datetime')[:10]  # YYYY-MM-DD format
        
        return {
            'title': title,
            'price': price,
            'condition': condition,
            'age': age,
            'location': location,
            'url': url,
            'details': details,
            'is_for_sale': '[For Sale]' in original_title or '[Reseller]' in original_title or '[Sale/Trade]' in original_title,
            'is_sold': is_sold,
            'listing_date': listing_date
        }
    except Exception as e:
        print(f"Error extracting details: {e}")
        return None

def print_table(phones, output_file=None, brand_filter=None, remove_sold=False, order_by='recent', remove_broken=False, max_price=None):
    # Filter for sale phones with prices and show what's being removed
    priced_phones = []
    for phone in phones:
        if phone['price'] is None:
            print(f"Removing {phone['title'][:50]}...: no price found - {phone['url']}")
        elif not phone.get('is_for_sale', False):
            print(f"Removing {phone['title'][:50]}...: not marked [For Sale] - {phone['url']}")
        else:
            priced_phones.append(phone)
    
    # Apply brand filter if specified
    if brand_filter:
        priced_phones = [p for p in priced_phones if brand_filter.lower() in p['title'].lower()]
    
    # Remove sold items if specified
    if remove_sold:
        priced_phones = [p for p in priced_phones if not p.get('is_sold', False)]
    
    # Remove broken items if specified
    if remove_broken:
        priced_phones = [p for p in priced_phones if not any(word in p['condition'].lower() or word in p['title'].lower() for word in ['broken', 'faulty', 'spares', 'parts'])]
    
    # Filter by max price if specified
    if max_price:
        priced_phones = [p for p in priced_phones if p['price'] <= max_price]
    
    # Sort by order_by parameter
    if order_by == 'price':
        priced_phones.sort(key=lambda x: x['price'])
    # 'recent' is default order (already in chronological order from scraping)
    
    if not priced_phones:
        output = "No phones with prices found."
        if output_file:
            with open(output_file, 'w') as f:
                f.write(output)
        else:
            print(output)
        return
    
    # Create ASCII table
    headers = ["Phone", "Price", "Status", "Listed", "Location", "Condition"]
    
    # Calculate column widths
    col_widths = [len(h) for h in headers]
    for phone in priced_phones:
        # Shorten title - keep brand and model only
        full_title = phone['title']
        words = full_title.split()
        if len(words) >= 3 and words[1].lower() == 'galaxy':
            title = f"{words[0]} {words[1]} {words[2]}"
        elif len(words) >= 3 and words[1].lower() == 'fold':
            title = f"{words[0]} {words[1]} {words[2]}"
        elif len(words) >= 2:
            title = f"{words[0]} {words[1]}"
        else:
            title = full_title
        title = title[:25] + "..." if len(title) > 25 else title
        price = f"R{phone['price']:,}"
        status = "Sold" if phone.get('is_sold', False) else "Available"
        listed = phone.get('listing_date', 'Unknown')[:10]
        location = phone['location'][:15] + "..." if len(phone['location']) > 15 else phone['location']
        condition = phone['condition'][:20] + "..." if len(phone['condition']) > 20 else phone['condition']
        
        col_widths[0] = max(col_widths[0], len(title))
        col_widths[1] = max(col_widths[1], len(price))
        col_widths[2] = max(col_widths[2], len(status))
        col_widths[3] = max(col_widths[3], len(listed))
        col_widths[4] = max(col_widths[4], len(location))
        col_widths[5] = max(col_widths[5], len(condition))
    
    # Build table
    separator = "+" + "+".join("-" * (w + 2) for w in col_widths) + "+"
    header_row = "|" + "|".join(f" {headers[i]:<{col_widths[i]}} " for i in range(len(headers))) + "|"
    
    table_lines = [separator, header_row, separator]
    
    for phone in priced_phones:
        # Shorten title - keep brand and model only
        full_title = phone['title']
        words = full_title.split()
        if len(words) >= 3 and words[1].lower() == 'galaxy':
            title = f"{words[0]} {words[1]} {words[2]}"
        elif len(words) >= 3 and words[1].lower() == 'fold':
            title = f"{words[0]} {words[1]} {words[2]}"
        elif len(words) >= 2:
            title = f"{words[0]} {words[1]}"
        else:
            title = full_title
        title = title[:25] + "..." if len(title) > 25 else title
        price = f"R{phone['price']:,}"
        status = "Sold" if phone.get('is_sold', False) else "Available"
        listed = phone.get('listing_date', 'Unknown')[:10]
        location = phone['location'][:15] + "..." if len(phone['location']) > 15 else phone['location']
        condition = phone['condition'][:20] + "..." if len(phone['condition']) > 20 else phone['condition']
        
        row = "|" + "|".join(f" {[title, price, status, listed, location, condition][i]:<{col_widths[i]}} " for i in range(len(headers))) + "|"
        table_lines.append(row)
    
    table_lines.append(separator)
    
    # Add detailed section
    table_lines.append("\n\nDETAILED LISTINGS:")
    table_lines.append("=" * 80)
    
    for i, phone in enumerate(priced_phones, 1):
        table_lines.append(f"\n{i}. {phone['title']}")
        table_lines.append(f"   Price: R{phone['price']:,}")
        if phone.get('is_sold', False):
            table_lines.append(f"   Status: Sold")
        table_lines.append(f"   Listed: {phone.get('listing_date', 'Unknown')}")
        table_lines.append(f"   Location: {phone['location']}")
        table_lines.append(f"   Age: {phone['age']}")
        table_lines.append(f"   Condition: {phone['condition']}")
        table_lines.append(f"   URL: {phone['url']}")
        
        # Add other details if available
        for key, value in phone['details'].items():
            if key not in ['Location', 'Age', 'Condition', 'Price']:
                table_lines.append(f"   {key}: {value}")
    
    output = "\n".join(table_lines)
    
    if output_file:
        with open(output_file, 'w') as f:
            f.write(output)
        print(f"Table saved to {output_file}")
    else:
        print(output)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Scrape phone listings from Carbonite')
    parser.add_argument('--out', help='Output file for table')
    parser.add_argument('--brand', help='Filter by brand (e.g., samsung, iphone, huawei)')
    parser.add_argument('--remove-sold', action='store_true', help='Remove sold items from results')
    parser.add_argument('--remove-broken', action='store_true', help='Remove broken/faulty items from results')
    parser.add_argument('--max-price', type=int, help='Maximum price filter (e.g., 5000 for R5,000)')
    parser.add_argument('--max-pages', type=int, default=10, help='Maximum pages to scrape (default: 10)')
    parser.add_argument('--single', help='Process a single URL instead of scraping pages')
    parser.add_argument('--order-by', choices=['recent', 'price'], default='recent', help='Sort order: recent (default) or price')
    args = parser.parse_args()
    
    print("Fetching phone listings from Carbonite...")
    if args.single:
        phones = [extract_phone_details(BeautifulSoup(get_cached_content(args.single, {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36'}), 'html.parser'), args.single)]
        phones = [p for p in phones if p is not None]
    else:
        phones = get_phone_listings(args.max_pages)
    
    if phones:
        print_table(phones, args.out, args.brand, args.remove_sold, args.order_by, args.remove_broken, args.max_price)
    else:
        print("No phone listings found.")
