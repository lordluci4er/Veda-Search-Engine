from flask import Flask, render_template, request, jsonify
from supabase import create_client
import os
import re
import math
from dotenv import load_dotenv

# .env se Supabase details load karein
load_dotenv()
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("❌ Error: SUPABASE_URL ya SUPABASE_KEY .env file mein nahi mili!")

# Supabase Client setup
supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

app = Flask(__name__)
STOP_WORDS = set(["the", "is", "at", "which", "on", "and", "a", "an", "to", "in", "of", "for", "with", "as", "by", "from", "it", "this", "that", "www", "com", "org", "net"])

def clean_text(text):
    text = text.lower()
    return [w for w in re.findall(r'\b[a-z]{2,20}\b', text) if w not in STOP_WORDS]

# --- MAIN SEARCH ENGINE LOGIC ---
def get_search_results(query):
    query_words = clean_text(query)
    if not query_words: return []

    # 1. Total Pages count laana (IDF ke liye)
    pages_resp = supabase.table("pages").select("url", count="exact").execute()
    total_docs = pages_resp.count
    
    if not total_docs or total_docs == 0: return []

    scores = {} # URL: Total TF-IDF Score
    page_data = {} # URL: Title

    for word in query_words:
        # 2. Kitne pages me yeh word aaya hai? (Document Frequency)
        df_resp = supabase.table("word_index").select("url", count="exact").eq("word", word).execute()
        doc_freq = df_resp.count
        
        if not doc_freq or doc_freq == 0: continue
            
        # 3. IDF Math Formula
        idf = math.log10(total_docs / doc_freq)
        
        # 4. Data fetch karna (JOIN query in Supabase style)
        # Hum 'pages' table se title aur total_words bhi ek hi baar me mangwa rahe hain
        word_data = supabase.table("word_index").select("url, count, pages(title, total_words)").eq("word", word).execute()
        
        for row in word_data.data:
            url = row['url']
            word_count = row['count']
            
            # Agar kisi wajah se page data delete ho gaya ho, toh skip karein
            page_info = row.get('pages')
            if not page_info: continue
            
            title = page_info.get('title', url)
            total_words = page_info.get('total_words', 1)
            
            page_data[url] = title
            
            # TF Math Formula
            tf = word_count / total_words
            
            # TF-IDF Score
            tfidf_score = tf * idf
            scores[url] = scores.get(url, 0) + tfidf_score

    # 5. Sort results highest score to lowest
    sorted_results = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:20]
    final_results = [{"url": url, "title": page_data[url], "score": round(score, 4)} for url, score in sorted_results]
        
    return final_results

# ==========================================
# 🌐 ROUTES (WEB & MOBILE KE LIYE)
# ==========================================

# 1. Home Page (Web Browser ke liye)
@app.route('/')
def home():
    return render_template('index.html')

# 2. Web Search Results (HTML Browser ke liye)
@app.route('/search')
def search():
    query = request.args.get('q', '').strip()
    if not query: 
        return render_template('index.html', results=[], query=query)
    
    results = get_search_results(query)
    return render_template('index.html', results=results, query=query)

# 3. API Search Results (Flutter / Mobile App ke liye) 📱🚀
@app.route('/api/search')
def api_search():
    query = request.args.get('q', '').strip()
    if not query:
        return jsonify({"results": [], "query": query})
        
    results = get_search_results(query)
    return jsonify({"results": results, "query": query})

if __name__ == '__main__':
    # Production ready port bind
    app.run(debug=True, host='0.0.0.0', port=5000)