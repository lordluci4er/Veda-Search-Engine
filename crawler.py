import requests
from bs4 import BeautifulSoup
from supabase import create_client
import os
import re
import time
from urllib.parse import urljoin, urlparse
from dotenv import load_dotenv

# .env se Supabase credentials load karna
load_dotenv()
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("❌ Error: SUPABASE_URL ya SUPABASE_KEY .env file mein nahi mili!")

# Supabase client initialize
supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

STOP_WORDS = set(["the", "is", "at", "which", "on", "and", "a", "an", "to", "in", "of", "for", "with", "as", "by", "from", "it", "this", "that", "www", "com", "org", "net"])

# Faltu URLs aur file types jinhe crawl nahi karna hai
JUNK_URL_PATTERNS = ['/login', '/signup', '/category/', '/tag/', '/author/', '?sort=', '.jpg', '.png', '.pdf', '.mp4', '.zip', '.css', '.js']

# 🛡️ SECURITY: Sirf in domains ko crawl karne ki permission hai (Safe & High Quality)
ALLOWED_DOMAINS = [
    "wikipedia.org", "github.com", "reddit.com", "quora.com", "linkedin.com",
    "bbc.com", "bbc.co.uk", "cnn.com", "nytimes.com", "indianexpress.com",
    "hindustantimes.com", "ndtv.com", "news18.com", "economictimes.com",
    "moneycontrol.com", "indiatimes.com", "aajtak.in", "abplive.com", "eenadu.net",
    "imdb.com", "cricbuzz.com", "espncricinfo.com", "espn.com",
    "amazon.com", "amazon.in", "flipkart.com", "myntra.com", "walmart.com",
    "apple.com", "microsoft.com", "samsung.com", "adobe.com", "canva.com",
    "eci.gov.in", "irctc.co.in", "zillow.com", "booking.com"
]

def clean_text(text):
    text = text.lower()
    words = re.findall(r'\b[a-z]{2,20}\b', text) # Sirf 2 se 20 letters ke valid words
    return [w for w in words if w not in STOP_WORDS]

def is_valid_url(url):
    parsed = urlparse(url)
    domain = parsed.netloc.lower()
    
    if not bool(domain) or not bool(parsed.scheme): return False
    
    # 1. Junk URL / File filter
    if any(junk in url.lower() for junk in JUNK_URL_PATTERNS): return False
    
    # 2. Domain Whitelist filter (Security)
    if not any(allowed in domain for allowed in ALLOWED_DOMAINS): return False
    
    return True

def crawl_and_index(seed_urls, max_pages=150):
    HEADERS = {
        'User-Agent': 'VedaBot/1.0 (Educational Search Engine; +https://veda-engine.onrender.com)',
        'Accept-Language': 'en-US,en;q=0.9'
    }

    urls_to_visit = list(seed_urls)
    visited_urls = set()
    
    # Database se pehle se crawled URLs nikalna taaki wapas crawl na ho
    try:
        response = supabase.table("pages").select("url").execute()
        for row in response.data:
            visited_urls.add(row['url'])
        print(f"📦 Pehle se database mein {len(visited_urls)} pages hain.")
    except Exception as e:
        print(f"⚠️ Warning: Database se purane URLs fetch nahi ho paye: {e}")

    while urls_to_visit and len(visited_urls) < max_pages:
        url = urls_to_visit.pop(0)
        if url in visited_urls: continue
            
        try:
            print(f"[{len(visited_urls) + 1}/{max_pages}] Crawling: {url}")
            # Timeout 5 sec aur bot friendly delay
            time.sleep(1) 
            response = requests.get(url, headers=HEADERS, timeout=5)
            
            if response.status_code != 200: continue
                
            visited_urls.add(url)
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Extract links
            for link_tag in soup.find_all('a', href=True):
                full_url = urljoin(url, link_tag['href'])
                # .split('#')[0] anchor tags hatane ke liye
                full_url = full_url.split('#')[0] 
                
                if is_valid_url(full_url) and full_url not in visited_urls and full_url not in urls_to_visit:
                    urls_to_visit.append(full_url)
            
            title = soup.title.string if soup.title else url
            # Headers aur paragraphs se clean text nikalna
            page_text = " ".join([p.get_text() for p in soup.find_all(['p', 'h1', 'h2', 'h3', 'li'])])
            words = clean_text(page_text)
            
            # FILTER: Quality Control
            total_words_in_page = len(words)
            if total_words_in_page < 100:
                print("   -> Skipped: Not enough text (Low Quality Data)")
                continue
            
            # --- SUPABASE DATABASE SAVING ---
            
            # 1. Page Details Save (Upsert)
            page_data = {"url": url, "title": title.strip(), "total_words": total_words_in_page}
            supabase.table("pages").upsert(page_data).execute()
            
            # 2. Word Counts Calculate karna
            word_counts = {}
            for word in words: 
                word_counts[word] = word_counts.get(word, 0) + 1
                
            # 3. Purane words delete karna (agar hum page wapas crawl kar rahe hain)
            supabase.table("word_index").delete().eq("url", url).execute()
            
            # 4. Naye words insert karna (Batching to avoid heavy load)
            word_rows = [{"word": word, "url": url, "count": count} for word, count in word_counts.items()]
            
            # Supabase ek baar mein 1000 rows insert kar sakta hai
            batch_size = 500
            for i in range(0, len(word_rows), batch_size):
                batch = word_rows[i:i+batch_size]
                supabase.table("word_index").insert(batch).execute()
            
            print(f"   -> ✅ Saved: {total_words_in_page} words indexed.")
            
        except Exception as e:
            print(f"   -> ❌ Error on {url}: {e}")
            visited_urls.add(url)

    print(f"\n✅ Khatam! High-Quality Data Supabase cloud mein save ho gaya hai.")

if __name__ == "__main__":
    # Seed URLs se crawling start hogi
    seed_urls = [
        "https://en.wikipedia.org/wiki/Artificial_intelligence",
        "https://indianexpress.com/",
        "https://www.bbc.com/news/technology"
    ]
    # Maximum 150 pages limit (Aap ise change kar sakte hain)
    crawl_and_index(seed_urls, max_pages=150)