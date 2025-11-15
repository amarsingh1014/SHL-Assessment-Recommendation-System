# FULL CATALOG SCRAPER (notebook cell)
# This cell crawls the product catalog across the requested ranges (no robots.txt check)
# and writes one combined CSV with columns: url, title, test_type (letters), test_type_full (labels), source_page
from pathlib import Path
import time
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from urllib.parse import urljoin
from bs4 import BeautifulSoup
import re
import pandas as pd

# configuration
BASE = "https://www.shl.com/products/product-catalog/"
PAGE_URL = BASE + "?start={start}&type={t}"
TYPES_AND_RANGES = [
    (1, range(0, 373, 12)),  # type=1 start=0..372 step=12
    (2, range(0, 133, 12)),  # type=2 start=0..132 step=12
]

# polite session with retries
session = requests.Session()
session.headers.update({
    "User-Agent": "AssessmentCrawler/0.1 (+https://your.project/)",
    "Accept-Language": "en-US,en;q=0.9",
})
retries = Retry(total=3, backoff_factor=0.5, status_forcelist=(429,500,502,503,504))
session.mount("https://", HTTPAdapter(max_retries=retries))
session.mount("http://", HTTPAdapter(max_retries=retries))

# canonical mapping letter -> full label
LETTER_TO_TYPE = {
    'A': 'Ability & Aptitude',
    'B': 'Biodata & Situational Judgement',
    'C': 'Competencies',
    'D': 'Development & 360',
    'E': 'Assessment Exercises',
    'K': 'Knowledge & Skills',
    'P': 'Personality & Behavior',
    'S': 'Simulations/Situational',
}
ALLOWED_LETTERS = ['P','S','K','B','A','C','D','E']
REV_LABEL = {v: k for k, v in LETTER_TO_TYPE.items()}


def fetch_html(url):
    try:
        r = session.get(url, timeout=20)
        r.raise_for_status()
        return r.text
    except Exception as e:
        print('fetch error:', url, e)
        return None


def canonicalize_url(href, base=BASE):
    if not href:
        return None
    return urljoin(base, href.split('#')[0].split('?')[0])


def parse_catalog_row(row):
    a = row.find('a', href=True)
    url = canonicalize_url(a['href']) if a else None
    title = a.get_text(' ', strip=True) if a else None

    labels = []
    for sel in ('.product-catalogue__key', '.product-catalogue__keys span', '.product-key', '.product-catalogue__label', 'td'):
        for el in row.select(sel):
            for attr in ('data-product-types', 'data-types', 'data-tooltip', 'title', 'aria-label'):
                v = el.get(attr)
                if v:
                    labels.append(v)
            txt = el.get_text(' ', strip=True)
            if txt:
                labels.append(txt)

    raw = [r.strip() for r in labels if r and str(r).strip()]
    tokens = []
    for r in raw:
        for part in re.split(r'[,/;|\\u2013\\u2014]+', r):
            p = part.strip()
            if p:
                tokens.append(p)
        for ch in re.findall(r'\b[A-Za-z0-9]\b', r):
            tokens.append(ch.upper())

    types = []
    for t in tokens:
        if not t:
            continue
        if len(t) == 1:
            up = t.upper()
            if up in LETTER_TO_TYPE and LETTER_TO_TYPE[up] not in types:
                types.append(LETTER_TO_TYPE[up])
            continue
        low = t.lower()
        if 'compet' in low and 'Competencies' not in types:
            types.append('Competencies')
        elif ('person' in low or 'behav' in low) and 'Personality & Behavior' not in types:
            types.append('Personality & Behavior')
        elif ('abil' in low or 'aptitud' in low) and 'Ability & Aptitude' not in types:
            types.append('Ability & Aptitude')
        elif ('biodata' in low or 'situat' in low or 'sjt' in low) and 'Biodata & Situational Judgement' not in types:
            types.append('Biodata & Situational Judgement')
        elif ('knowledge' in low or 'skill' in low or '.net' in low) and 'Knowledge & Skills' not in types:
            types.append('Knowledge & Skills')
        elif ('simulation' in low or 'situational' in low) and 'Simulations/Situational' not in types:
            types.append('Simulations/Situational')
        elif ('development' in low or '360' in low) and 'Development & 360' not in types:
            types.append('Development & 360')
        elif 'exercise' in low and 'Assessment Exercises' not in types:
            types.append('Assessment Exercises')
        else:
            if len(t) > 2 and t not in types:
                types.append(t)

    # convert types to allowed letter codes
    codes = []
    for lbl in types:
        letter = REV_LABEL.get(lbl)
        if letter and letter in ALLOWED_LETTERS and letter not in codes:
            codes.append(letter)
    # fallback: detect single-letter tokens
    if not codes:
        for token in tokens:
            if isinstance(token, str) and len(token) == 1 and token.upper() in LETTER_TO_TYPE:
                l = token.upper()
                if l not in codes and l in ALLOWED_LETTERS:
                    codes.append(l)

    return {'url': url, 'title': title, 'types': types, 'codes': codes}

# crawl all pages
collected = []
seen_urls = set()
page_count = 0
for t, rng in TYPES_AND_RANGES:
    for start in rng:
        page_count += 1
        page_url = PAGE_URL.format(start=start, t=t)
        print(f'Fetching page: type={t} start={start} ({page_count})')
        html = fetch_html(page_url)
        if not html:
            print('  failed to fetch, skipping')
            continue
        soup = BeautifulSoup(html, 'lxml')
        rows = soup.select('tr[data-course-id], tr[data-product-id], tr')
        for r in rows:
            info = parse_catalog_row(r)
            if info['url'] and info['title']:
                if info['url'] in seen_urls:
                    continue
                seen_urls.add(info['url'])
                info['source_page'] = page_url
                collected.append(info)
        # polite pause
        time.sleep(0.25)

print('Total unique items collected:', len(collected))

# build dataframe and save
if not collected:
    print('No items collected — run cell interactively to debug selectors')
else:
    df = pd.DataFrame(collected)
    df = df.drop_duplicates(subset=['url']).reset_index(drop=True)
    df['test_type'] = df['codes'].apply(lambda lst: ','.join(lst))
    def codes_to_full(codes_str):
        if not codes_str:
            return ''
        parts = [c.strip() for c in codes_str.split(',') if c.strip()]
        return ', '.join([LETTER_TO_TYPE.get(p, p) for p in parts])
    df['test_type_full'] = df['test_type'].apply(codes_to_full)

    data_dir = Path('..') / 'data'
    data_dir.mkdir(parents=True, exist_ok=True)
    combined_file = data_dir / 'all_links_with_tags.csv'
    df.to_csv(combined_file, index=False)
    print('Saved combined CSV:', combined_file, 'rows:', len(df))
    print(df.head(20))
