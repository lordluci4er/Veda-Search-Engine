import requests
from bs4 import BeautifulSoup
from supabase import create_client
import os
import re
import time
import heapq
import urllib.robotparser
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse
from dotenv import load_dotenv

# XML Parser warning ko chupane ke liye (Agar by chance koi XML aa jaye)
import warnings
from bs4 import XMLParsedAsHTMLWarning
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

# .env se Supabase credentials load karna
load_dotenv()
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("❌ Error: SUPABASE_URL ya SUPABASE_KEY .env file mein nahi mili!")

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

STOP_WORDS = set([
    "the", "is", "at", "which", "on", "and", "a", "an", "to", "in", "of", "for", "with", "as", "by", "from", "it", 
    "this", "that", "www", "com", "org", "net", "you", "your", "can", "they", "their", "are", "have", "has", "had", 
    "been", "will", "would", "should", "could", "about", "more", "page", "home", "contact", "privacy", "policy", 
    "terms", "rights", "reserved", "click", "here", "read", "view", "menu", "search"
])

# 🛠️ FIX 1: '.xml' aur '.json' ko junk mein daal diya taaki HTML parser inme na ghuse
JUNK_URL_PATTERNS = [
    '/login', '/signup', '/category/', '/tag/', '/author/', '?sort=', 
    '.jpg', '.png', '.pdf', '.mp4', '.zip', '.css', '.js', '/cart', 
    '/checkout', 'privacy-policy', 'terms-of-service', '/search?',
    '.xml', '.json' 
]

ALLOWED_DOMAINS = [
    "wikipedia.org", "britannica.com", "github.com", "docs.python.org", 
    "developer.mozilla.org", "techcrunch.com", "khanacademy.org", 
    "nationalgeographic.com", "space.com", "sciencenews.org", "healthline.com", 
    "webmd.com", "mayoclinic.org", "economictimes.com", "moneycontrol.com", 
    "investopedia.com", "forbes.com", "bbc.com", "cnn.com", "nytimes.com", 
    "indianexpress.com", "thehindu.com", "imdb.com", "espncricinfo.com", 
    "cricbuzz.com", "reddit.com", "quora.com", "stackoverflow.com"
]

def clean_text(text):
    text = text.lower()
    words = re.findall(r'\b[a-z]{3,20}\b', text) 
    return [w for w in words if w not in STOP_WORDS]

def is_valid_url(url):
    parsed = urlparse(url)
    domain = parsed.netloc.lower()
    
    if not bool(domain) or not bool(parsed.scheme): return False
    
    if "wikipedia.org" in domain:
        if any(junk in url.lower() for junk in ['/login', '/signup', '/search?', '.jpg', '.png', '.xml']): return False
    else:
        if any(junk in url.lower() for junk in JUNK_URL_PATTERNS): return False
        
    if not any(allowed in domain for allowed in ALLOWED_DOMAINS): return False
    return True

def can_crawl(url, user_agent="VedaBot/2.0"):
    parsed = urlparse(url)
    domain = f"{parsed.scheme}://{parsed.netloc}"
    robots_url = urljoin(domain, "/robots.txt")
    rp = urllib.robotparser.RobotFileParser()
    
    try:
        response = requests.get(robots_url, timeout=3)
        if response.status_code == 200:
            rp.parse(response.text.splitlines())
            return rp.can_fetch(user_agent, url)
    except:
        pass 
    return True

def get_sitemap_links(base_url):
    parsed = urlparse(base_url)
    domain = f"{parsed.scheme}://{parsed.netloc}"
    sitemap_url = urljoin(domain, "/sitemap.xml")
    
    try:
        response = requests.get(sitemap_url, timeout=5)
        if response.status_code == 200:
            root = ET.fromstring(response.content)
            ns = {'ns': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
            links = [loc.text for loc in root.findall('.//ns:loc', ns)]
            return links[:50] 
    except:
        pass
    return []

# 🚀 FINAL ROBUST CRAWLER (Auto-Stop + Incremental)
def crawl_and_index(seed_urls, max_new_pages=500):
    HEADERS = {
        'User-Agent': 'VedaBot/2.0 (Educational Search Engine; Smart-Crawler)',
        'Accept-Language': 'en-US,en;q=0.9'
    }

    visited_urls = set()
    queued_urls = set()
    urls_to_visit = [] 
    
    # 🌟 FEATURE 1: Incremental DB Sync (Memory Efficient)
    try:
        print("📦 Database se purane URLs check kiye ja rahe hain...")
        response = supabase.table("pages").select("url").execute()
        for row in response.data:
            visited_urls.add(row['url'])
        print(f"✅ Database mein already {len(visited_urls)} pages hain. Crawler inhe skip karega.")
    except Exception as e:
        print(f"⚠️ Warning: Database fetch issue: {e}")

    print("🔍 Seed URLs aur Sitemaps load kiye ja rahe hain...")
    for url in seed_urls:
        if url not in visited_urls:
            heapq.heappush(urls_to_visit, (0, url))
            queued_urls.add(url)
        
        sitemap_links = get_sitemap_links(url)
        for link in sitemap_links:
            if is_valid_url(link) and link not in visited_urls and link not in queued_urls:
                heapq.heappush(urls_to_visit, (1, link))
                queued_urls.add(link)

    # Variables for tracking progress
    crawled_count = 0
    consecutive_failures = 0
    MAX_FAILURES_ALLOWED = 30 # 🛑 AUTO-STOP Limit

    while urls_to_visit and crawled_count < max_new_pages:
        priority, url = heapq.heappop(urls_to_visit)
        
        # Check agar URL memory me already visited hai
        if url in visited_urls: continue
        
        # 🛑 FEATURE 2: AUTO-STOP Logic
        if consecutive_failures >= MAX_FAILURES_ALLOWED:
            print(f"\n🛑 AUTO-STOP: Crawler ko lagatar {MAX_FAILURES_ALLOWED} kharab/error URLs mile hain. Stopping safely.")
            break
            
        if not can_crawl(url):
            # print(f" 🤖 -> Skipped (Robots.txt): {url}")
            visited_urls.add(url)
            consecutive_failures += 1
            continue
            
        try:
            print(f"[{crawled_count + 1}/{max_new_pages}] Crawling: {url}")
            time.sleep(1) 
            
            # 🛠️ FIX 2: Strong Timeout & Connection handling
            response = requests.get(url, headers=HEADERS, timeout=7)
            
            if response.status_code != 200: 
                visited_urls.add(url)
                consecutive_failures += 1
                continue
                
            visited_urls.add(url)
            soup = BeautifulSoup(response.text, 'html.parser')
            
            for link_tag in soup.find_all('a', href=True):
                full_url = urljoin(url, link_tag['href']).split('#')[0] 
                if is_valid_url(full_url) and full_url not in visited_urls and full_url not in queued_urls:
                    priority_score = full_url.count('/') 
                    heapq.heappush(urls_to_visit, (priority_score, full_url))
                    queued_urls.add(full_url)
            
            title = soup.title.string if soup.title else url
            page_text = " ".join([p.get_text() for p in soup.find_all(['p', 'h1', 'h2', 'h3', 'li'])])
            words = clean_text(page_text)
            
            total_words_in_page = len(words)
            if total_words_in_page < 250:
                print("   -> 🚫 Skipped: Content kam hai.")
                consecutive_failures += 1
                continue
            
            html_tag = soup.find('html')
            language = 'en'
            if html_tag and html_tag.get('lang'):
                language = html_tag['lang'].split('-')[0].lower()
            
            meta_desc = soup.find('meta', attrs={'name': 'description'})
            if meta_desc and meta_desc.get('content'):
                snippet = meta_desc['content'][:250]
            else:
                snippet = page_text[:250] + "..." if len(page_text) > 250 else page_text
            
            # --- DATABASE SAVING ---
            page_data = {
                "url": url, 
                "title": title.strip(), 
                "total_words": total_words_in_page,
                "snippet": snippet.strip(),
                "language": language
            }
            supabase.table("pages").upsert(page_data).execute()
            
            word_counts = {}
            for word in words: 
                word_counts[word] = word_counts.get(word, 0) + 1
                
            supabase.table("word_index").delete().eq("url", url).execute()
            
            word_rows = [{"word": word, "url": url, "count": count} for word, count in word_counts.items()]
            
            batch_size = 500
            for i in range(0, len(word_rows), batch_size):
                batch = word_rows[i:i+batch_size]
                supabase.table("word_index").insert(batch).execute()
            
            # SUCCESS! Count badhao aur failures reset karo
            crawled_count += 1
            consecutive_failures = 0
            print(f"   -> ✅ Naya Page Saved! Words: {total_words_in_page}")
            
        except requests.exceptions.Timeout:
            print(f"   -> ⏳ Timeout Error (Website slow hai): {url}")
            visited_urls.add(url)
            consecutive_failures += 1
        except requests.exceptions.ConnectionError:
            print(f"   -> 🔌 Connection Error (Server reject kiya): {url}")
            visited_urls.add(url)
            consecutive_failures += 1
        except Exception as e:
            print(f"   -> ❌ General Error: {e}")
            visited_urls.add(url)
            consecutive_failures += 1

    print(f"\n🎯 Session Complete! {crawled_count} NAYE pages database mein add hue hain.")

if __name__ == "__main__":
    seed_urls = [
        "https://www.khanacademy.org/",             
        "https://www.healthline.com/nutrition",     
        "https://www.investopedia.com/",            
        "https://en.wikipedia.org/wiki/Technology", 
        "https://www.space.com/news",               
        "https://www.thehindu.com/news/national/",  
        "https://www.espncricinfo.com/"             
    ]
    
    # Har run mein ye sirf 50 NAYE pages dhundhega. 
    # (Aap isko 500 ya 1000 bhi kar sakte hain)
    crawl_and_index(seed_urls, max_new_pages=50)