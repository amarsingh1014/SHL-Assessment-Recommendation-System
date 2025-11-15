#!/usr/bin/env python3
"""Scrape assessment duration (minutes) for each product URL listed in data/all_links_with_tags.csv

Creates data/all_links_with_tags_with_duration.csv with an added column `duration_minutes`.

Behavior:
- If output file exists, it will be loaded and the script will resume only for rows with missing duration.
- Saves progress every 10 items.
- Uses requests with retries and BeautifulSoup to parse page text and extract minutes.
"""
from pathlib import Path
import time
import re
import csv
import sys
from typing import Optional

import requests
from bs4 import BeautifulSoup
from urllib3.util.retry import Retry
from requests.adapters import HTTPAdapter
import pandas as pd


def make_session(retries: int = 3, backoff: float = 0.5, status_forcelist=(500, 502, 503, 504)) -> requests.Session:
    s = requests.Session()
    retry = Retry(total=retries, backoff_factor=backoff, status_forcelist=status_forcelist, allowed_methods=frozenset(['GET', 'POST']))
    adapter = HTTPAdapter(max_retries=retry)
    s.mount('http://', adapter)
    s.mount('https://', adapter)
    s.headers.update({'User-Agent': 'assessment-duration-scraper/1.0 (+https://example.invalid)'})
    return s


def parse_duration_from_html(html: str) -> Optional[int]:
    """Try multiple heuristics to extract minutes from the product page HTML.

    Returns the integer minutes if found, otherwise None.
    """
    if not html:
        return None
    soup = BeautifulSoup(html, 'html.parser')

    # 1) Look for heading 'Assessment length' then next <p> or sibling text
    for htag in ('h1','h2','h3','h4','h5','h6'):
        for h in soup.find_all(htag):
            txt = (h.get_text(separator=' ', strip=True) or '').lower()
            if 'assessment length' in txt or 'assessment length' in txt:
                # try next sibling paragraphs
                sib = h.find_next_sibling()
                if sib and sib.get_text(strip=True):
                    m = re.search(r"(\d{1,3})\s*(?:minutes|min)", sib.get_text())
                    if m:
                        return int(m.group(1))
                    # also check for patterns like '= 49' or '49' alone
                    m2 = re.search(r"=\s*(\d{1,3})", sib.get_text())
                    if m2:
                        return int(m2.group(1))

    # 2) Look for text nodes that mention 'Approximate' and 'Completion' or 'Completion Time'
    # use `string=` (supported) instead of the deprecated `text=` argument
    candidates = soup.find_all(string=re.compile(r'approximate.*completion|completion time', re.I))
    for t in candidates:
        parent = t.parent
        # search parent and sibling text for a minutes pattern
        text_block = ' '.join(filter(None, [parent.get_text(' ', strip=True), parent.find_next_sibling().get_text(' ', strip=True) if parent.find_next_sibling() else '']))
        m = re.search(r"(\d{1,3})\s*(?:minutes|min)", text_block)
        if m:
            return int(m.group(1))
        m2 = re.search(r"=\s*(\d{1,3})", text_block)
        if m2:
            return int(m2.group(1))

    # 3) Broad regex search across visible text for 'XX minutes'
    all_text = soup.get_text(' ', strip=True)
    m = re.search(r"(\d{1,3})\s*(?:minutes|min)", all_text)
    if m:
        return int(m.group(1))

    # 4) As fallback, look for '= 49' pattern anywhere
    m2 = re.search(r"=\s*(\d{1,3})", all_text)
    if m2:
        return int(m2.group(1))

    return None


def parse_meta_from_html(html: str) -> dict:
    """Extract duration (minutes), description, job levels, and languages from HTML.

    Returns a dict with keys: duration_minutes (int|None), description (str|None),
    job_levels (str|None), languages (str|None).
    """
    result = {
        'duration_minutes': None,
        'description': None,
        'job_levels': None,
        'languages': None,
    }
    if not html:
        return result

    soup = BeautifulSoup(html, 'html.parser')

    # Duration using existing heuristics
    try:
        duration = parse_duration_from_html(html)
        result['duration_minutes'] = int(duration) if duration is not None else None
    except Exception:
        result['duration_minutes'] = None

    # Helper: find by heading (h1..h6) text and return nearby paragraph text
    def find_heading_text(keywords):
        for htag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
            for h in soup.find_all(htag):
                txt = (h.get_text(separator=' ', strip=True) or '').strip()
                if any(k.lower() in txt.lower() for k in keywords):
                    # Prefer a next sibling paragraph
                    sib = h.find_next_sibling()
                    if sib and sib.name == 'p' and sib.get_text(strip=True):
                        return sib.get_text(' ', strip=True)
                    # fallback: first paragraph inside the same container
                    parent = h.parent
                    if parent:
                        p = parent.find('p')
                        if p and p.get_text(strip=True):
                            return p.get_text(' ', strip=True)
                        # fallback: lists inside the same container
                        ul = parent.find(['ul','ol'])
                        if ul:
                            items = [li.get_text(' ', strip=True) for li in ul.find_all('li')]
                            if items:
                                return ', '.join(items)
                        # fallback: definition lists
                        dl = parent.find('dl')
                        if dl:
                            dts = [dt.get_text(' ', strip=True) for dt in dl.find_all('dt')]
                            dds = [dd.get_text(' ', strip=True) for dd in dl.find_all('dd')]
                            pairs = []
                            for a,b in zip(dts, dds):
                                pairs.append(f"{a}: {b}")
                            if pairs:
                                return '; '.join(pairs)
                    # fallback: next text node
                    nxt = h.find_next()
                    if nxt and getattr(nxt, 'get_text', None):
                        t = nxt.get_text(' ', strip=True)
                        if t:
                            return t
                    return txt
        return None

    # Description: try heading 'Description' then meta description
    desc = find_heading_text(['description'])
    if not desc:
        meta = soup.find('meta', attrs={'name': 'description'})
        if meta and meta.get('content'):
            desc = meta.get('content').strip()
    # try JSON-LD description
    if not desc:
        for script in soup.find_all('script', type='application/ld+json'):
            try:
                import json
                j = json.loads(script.string or '{}')
                if isinstance(j, dict) and 'description' in j and j['description']:
                    desc = j['description'].strip()
                    break
                # sometimes it's a list
                if isinstance(j, list):
                    for item in j:
                        if isinstance(item, dict) and item.get('description'):
                            desc = item.get('description').strip()
                            break
                    if desc:
                        break
            except Exception:
                continue
    result['description'] = desc

    # Job levels
    jl = find_heading_text(['job level', 'job levels'])
    result['job_levels'] = jl

    # Languages
    langs = find_heading_text(['language', 'languages'])
    # Sometimes languages are in lists or comma separated; normalize whitespace
    if langs:
        langs = ' '.join(langs.split())
    result['languages'] = langs

    return result


def main():
    root = Path(__file__).resolve().parents[1]
    in_csv = root / 'data' / 'all_links_with_tags.csv'
    out_csv = root / 'data' / 'all_links_with_tags_with_duration.csv'

    if not in_csv.exists():
        print('Source CSV not found at', in_csv)
        sys.exit(1)

    print('Loading', in_csv)
    df = pd.read_csv(in_csv)

    # ensure url column exists
    if 'url' not in df.columns:
        print('Input CSV has no `url` column')
        sys.exit(1)

    # Prepare output frame (resume support)
    if out_csv.exists():
        out_df = pd.read_csv(out_csv)
    else:
        out_df = df.copy()

    # Ensure our target columns exist
    for col in ('duration_minutes', 'description', 'job_levels', 'languages'):
        if col not in out_df.columns:
            out_df[col] = pd.NA

    session = make_session()

    total = len(out_df)
    print(f'Total rows in file: {total}')

    # iterate rows and fetch when any attribute is missing
    saved = 0
    seq = 0
    for seq, (idx, row) in enumerate(out_df.iterrows(), start=1):
        # process only rows missing any of the target attributes
        if pd.notna(row.get('duration_minutes')) and pd.notna(row.get('description')) and pd.notna(row.get('job_levels')) and pd.notna(row.get('languages')):
            continue

        url = row.get('url')
        if not url or not isinstance(url, str):
            out_df.at[idx, 'duration_minutes'] = pd.NA
            continue

        try:
            print(f'[seq={seq}/{total} idx={idx}] GET {url}')
            resp = session.get(url, timeout=15)
            html = resp.text if resp.status_code == 200 else ''
            meta = parse_meta_from_html(html)
            out_df.at[idx, 'duration_minutes'] = int(meta['duration_minutes']) if meta['duration_minutes'] is not None else pd.NA
            out_df.at[idx, 'description'] = meta['description'] if meta['description'] is not None else pd.NA
            out_df.at[idx, 'job_levels'] = meta['job_levels'] if meta['job_levels'] is not None else pd.NA
            out_df.at[idx, 'languages'] = meta['languages'] if meta['languages'] is not None else pd.NA
        except Exception as e:
            print('Error fetching', url, e)
            out_df.at[idx, 'duration_minutes'] = pd.NA
            out_df.at[idx, 'description'] = pd.NA
            out_df.at[idx, 'job_levels'] = pd.NA
            out_df.at[idx, 'languages'] = pd.NA

        # polite pause
        time.sleep(0.5)

        # periodic save
        # periodic save every 10 processed items
        if seq % 10 == 0:
            out_df.to_csv(out_csv, index=False)
            saved += 1
            print('Progress saved (', seq, 'items processed ) ->', out_csv)

    # final save
    out_df.to_csv(out_csv, index=False)
    print('Done. Wrote', out_csv, 'rows:', len(out_df))


if __name__ == '__main__':
    main()
