import re, requests
from bs4 import BeautifulSoup

def clean_text(s: str) -> str:
    if not s: return ""
    s = re.sub(r"\s+", " ", str(s)).strip()
    return s

def fetch_url_text(url: str, timeout=8) -> str:
    try:
        r = requests.get(url, timeout=timeout, headers={"User-Agent":"Mozilla/5.0"})
        r.raise_for_status()
    except Exception:
        return ""
    soup = BeautifulSoup(r.text, "html.parser")
    # Remove noisy tags
    for tag in soup(["script","style","noscript","header","footer","nav","aside"]):
        tag.decompose()
    txt = " ".join(t.strip() for t in soup.stripped_strings)
    return clean_text(txt)[:20000]  # cap for safety
