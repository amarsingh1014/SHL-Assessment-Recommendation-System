#!/usr/bin/env python3
"""Scrape catalog pages and extract flags per product:
- url
- remote_testing (True/False)
- adaptive_irt (True/False)
- source_page

Iterates type=1 start=0..372 step=12 and type=2 start=0..132 step=12.
Saves results to data/catalog_flags.csv
"""
from pathlib import Path
import time
import csv
import sys
import requests
from bs4 import BeautifulSoup
from urllib3.util.retry import Retry
from requests.adapters import HTTPAdapter


def make_session(retries: int = 3, backoff: float = 0.5):
    s = requests.Session()
    retry = Retry(total=retries, backoff_factor=backoff, status_forcelist=(500,502,503,504), allowed_methods=frozenset(['GET']))
    adapter = HTTPAdapter(max_retries=retry)
    s.mount('http://', adapter)
    s.mount('https://', adapter)
    s.headers.update({'User-Agent': 'catalog-flags-scraper/1.0'})
    return s


def parse_catalog_page(html: str, base_url: str):
    """Return list of dicts {url, remote, adaptive, source_page} found on the page."""
    soup = BeautifulSoup(html, 'html.parser')
    rows = []

    # find table rows that represent products. look for tr with data-course-id attribute
    for tr in soup.select('tr[data-course-id]'):
        try:
            tds = tr.find_all('td')
            if not tds:
                continue

            # URL: first td likely contains a link
            url = None
            a = tr.find('a', href=True)
            if a:
                href = a['href']
                # make absolute if necessary
                if href.startswith('/'):
                    url = base_url.rstrip('/') + href
                else:
                    url = href

            # Depending on table layout, second td -> remote, third td -> adaptive
            remote = False
            adaptive = False
            # find the tds that are the 'general' columns (span with catalogue__circle -yes)
            # fallback: use index positions 1 and 2
            # attempt to detect span with class containing '-yes'
            if len(tds) >= 3:
                # td[1] -> remote
                if tds[1].select_one('span.catalogue__circle.-yes') or tds[1].select_one('span.catalogue__circle.-yes'):
                    remote = True
                # td[2] -> adaptive
                if tds[2].select_one('span.catalogue__circle.-yes') or tds[2].select_one('span.catalogue__circle.-yes'):
                    adaptive = True
            else:
                # try looking for spans in row
                spans = tr.select('span.catalogue__circle.-yes')
                if spans:
                    # best-effort: if one span => remote=True, if two => remote and adaptive
                    if len(spans) >= 1:
                        remote = True
                    if len(spans) >= 2:
                        adaptive = True

            rows.append({'url': url, 'remote_testing': 'yes' if remote else 'no', 'adaptive_irt': 'yes' if adaptive else 'no'})
        except Exception:
            continue

    return rows


def main():
    root = Path(__file__).resolve().parents[1]
    out_csv = root / 'data' / 'catalog_flags.csv'
    base_url = 'https://www.shl.com'

    session = make_session()

    ranges = [(1, range(0, 373, 12)), (2, range(0, 133, 12))]

    results = []
    seen = set()

    for t, rng in ranges:
        for start in rng:
            page_url = f"{base_url}/products/product-catalog/?start={start}&type={t}"
            print('GET', page_url)
            try:
                resp = session.get(page_url, timeout=15)
                html = resp.text if resp.status_code == 200 else ''
                rows = parse_catalog_page(html, base_url)
                for r in rows:
                    if not r['url']:
                        continue
                    key = (r['url'], r['remote_testing'], r['adaptive_irt'])
                    if r['url'] in seen:
                        # update seen but keep first occurrence
                        continue
                    seen.add(r['url'])
                    r['source_page'] = page_url
                    results.append(r)
            except Exception as e:
                print('Error fetching', page_url, e)

            time.sleep(0.3)

    # write CSV
    with out_csv.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=['url', 'remote_testing', 'adaptive_irt', 'source_page'])
        writer.writeheader()
        for r in results:
            writer.writerow(r)

    print('Wrote', out_csv, 'rows:', len(results))


if __name__ == '__main__':
    main()
