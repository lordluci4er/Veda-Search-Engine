# crawler.py
import requests
from bs4 import BeautifulSoup
import sqlite3
import os
import re
from urllib.parse import urljoin, urlparse

STOP_WORDS = set(["the", "is", "at", "which", "on", "and", "a", "an", "to", "in", "of", "for", "with", "as", "by", "from", "it", "this", "that"])

# Faltu URLs jinhe crawl nahi karna hai
JUNK_URL_PATTERNS = ['/login', '/signup', '/category/', '/tag/', '/author/', '?sort=']

def clean_text(text):
    text = text.lower()
    words = re.findall(r'\b[a-z]{2,20}\b', text) # Sirf 2 se 20 letters ke valid words
    return [w for w in words if w not in STOP_WORDS]

def is_valid_url(url):
    parsed = urlparse(url)
    if not bool(parsed.netloc) or not bool(parsed.scheme): return False
    # Junk filter apply karna
    if any(junk in url.lower() for junk in JUNK_URL_PATTERNS): return False
    return True

def setup_database():
    """Anti-Hang Database Setup with Indexing"""
    conn = sqlite3.connect('search_engine.db')
    c = conn.cursor()
    # TF-IDF ke liye total_words store karna zaroori hai
    c.execute('CREATE TABLE IF NOT EXISTS pages (url TEXT PRIMARY KEY, title TEXT, total_words INTEGER)')
    c.execute('CREATE TABLE IF NOT EXISTS word_index (word TEXT, url TEXT, count INTEGER, PRIMARY KEY(word, url))')
    # SUPER SPEED: Word searching ko fast banane ke liye Index lagana
    c.execute('CREATE INDEX IF NOT EXISTS idx_word ON word_index(word)')
    conn.commit()
    return conn

def crawl_and_index(seed_urls, max_pages=50):
    conn = setup_database()
    c = conn.cursor()

    HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0'}

    urls_to_visit = list(seed_urls)
    visited_urls = set()
    
    c.execute('SELECT url FROM pages')
    for row in c.fetchall(): visited_urls.add(row[0])

    while urls_to_visit and len(visited_urls) < max_pages:
        url = urls_to_visit.pop(0)
        if url in visited_urls: continue
            
        try:
            print(f"[{len(visited_urls) + 1}/{max_pages}] Crawling: {url}")
            response = requests.get(url, headers=HEADERS, timeout=5)
            if response.status_code != 200: continue
                
            visited_urls.add(url)
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Extract links
            for link_tag in soup.find_all('a', href=True):
                full_url = urljoin(url, link_tag['href'])
                if is_valid_url(full_url) and full_url not in visited_urls and full_url not in urls_to_visit:
                    if "en.wikipedia.org" in full_url: # Aap ise hata sakte hain agar poora internet crawl karna ho
                        urls_to_visit.append(full_url)
            
            title = soup.title.string if soup.title else url
            page_text = " ".join([p.get_text() for p in soup.find_all(['p', 'h1', 'h2', 'h3'])])
            words = clean_text(page_text)
            
            # FILTER: Agar page par 100 se kam words hain, toh skip karo (Quality control)
            total_words_in_page = len(words)
            if total_words_in_page < 100:
                print("   -> Skipped: Not enough text (Low Quality Data)")
                continue
            
            # DB Save
            c.execute('INSERT OR REPLACE INTO pages (url, title, total_words) VALUES (?, ?, ?)', (url, title.strip(), total_words_in_page))
            
            word_counts = {}
            for word in words: word_counts[word] = word_counts.get(word, 0) + 1
                
            for word, count in word_counts.items():
                c.execute('INSERT OR REPLACE INTO word_index (word, url, count) VALUES (?, ?, ?)', (word, url, count))
            
            conn.commit()
        except Exception as e:
            visited_urls.add(url)

    conn.close()
    print(f"\n✅ Khatam! High-Quality Data 'search_engine.db' mein save ho gaya hai.")

if __name__ == "__main__":
    seed_urls = ["https://en.wikipedia.org/wiki/Artificial_intelligence"]
    crawl_and_index(seed_urls, max_pages=50) # Maine limit badha di hai thoda aur data laane ke liye