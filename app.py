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
    raise ValueError("❌ Error: SUPABASE_URL ya SUPABASE_KEY environment variables mein nahi mili!")

# Supabase Client setup
supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

app = Flask(__name__)
STOP_WORDS = set(["the", "is", "at", "which", "on", "and", "a", "an", "to", "in", "of", "for", "with", "as", "by", "from", "it", "this", "that", "www", "com", "org", "net"])

def clean_text(text):
    text = text.lower()
    return [w for w in re.findall(r'\b[a-z]{2,20}\b', text) if w not in STOP_WORDS]

# --- MAIN SEARCH ENGINE LOGIC ---
# Yahan 'lang' parameter add kiya gaya hai
def get_search_results(query, lang=None):
    print(f"\n--- DEBUG: Search Started for '{query}' | Lang: {lang} ---")
    query_words = clean_text(query)
    print(f"DEBUG: Cleaned words -> {query_words}")
    if not query_words: 
        print("DEBUG: Query khali ho gayi stop-words ke baad.")
        return []

    try:
        # 1. Total Pages count laana
        pages_resp = supabase.table("pages").select("url", count="exact").limit(1).execute()
        total_docs = pages_resp.count
        print(f"DEBUG: Total documents in Database -> {total_docs}")
        
        if not total_docs or total_docs == 0: 
            return []

        scores = {} 
        page_titles = {} 
        page_word_counts = {}
        page_snippets = {} # Naya dictionary snippet store karne ke liye

        for word in query_words:
            # 2. Document Frequency
            df_resp = supabase.table("word_index").select("url", count="exact").eq("word", word).limit(1).execute()
            doc_freq = df_resp.count
            
            if not doc_freq or doc_freq == 0: continue
                
            # 3. IDF Math Formula
            idf = math.log10(total_docs / doc_freq)
            
            # 4. Data fetch karna (WITHOUT JOIN - SAFE METHOD)
            word_data = supabase.table("word_index").select("url, count").eq("word", word).execute()
            
            urls_for_word = [row['url'] for row in word_data.data]
            if not urls_for_word: continue
            
            # --- YAHAN UPDATE KIYA HAI ---
            # 'pages' table se ab snippet aur language bhi laayenge
            query_builder = supabase.table("pages").select("url, title, total_words, snippet, language").in_("url", urls_for_word)
            
            # Agar user ne lang select kiya hai, toh filter laga do (e.g., 'hi' ya 'en')
            if lang:
                query_builder = query_builder.eq("language", lang)
                
            pages_data = query_builder.execute()
            
            # Map banayenge fast access ke liye
            for p in pages_data.data:
                url = p['url']
                page_titles[url] = p.get('title', url)
                page_word_counts[url] = p.get('total_words', 1)
                # Agar snippet DB mein nahi hai, toh default text dikhayega
                page_snippets[url] = p.get('snippet', 'No description available for this page.')
            
            # TF-IDF calculation
            for row in word_data.data:
                url = row['url']
                word_count = row['count']
                
                # Agar URL language filter ki wajah se pages_data mein nahi aaya, toh skip karo
                if url not in page_word_counts: continue
                
                total_words = page_word_counts[url]
                tf = word_count / total_words
                tfidf_score = tf * idf
                
                scores[url] = scores.get(url, 0) + tfidf_score

        # 5. Sort results
        sorted_results = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:20]
        
        # --- JSON RESPONSE MEIN SNIPPET ADD KIYA HAI ---
        final_results = [
            {
                "url": url, 
                "title": page_titles[url], 
                "snippet": page_snippets[url], 
                "score": round(score, 4)
            } 
            for url, score in sorted_results
        ]
        
        print(f"DEBUG: Returning {len(final_results)} results.")
        return final_results

    except Exception as e:
        print(f"❌ DATABASE ERROR: {e}")
        return []

# ==========================================
# 🌐 ROUTES
# ==========================================

@app.route('/')
def home():
    return render_template('index.html')

@app.route('/search')
def search():
    query = request.args.get('q', '').strip()
    lang = request.args.get('lang', '').strip() # Browser se language parameter
    
    if not query: 
        return render_template('index.html', results=[], query=query)
    
    results = get_search_results(query, lang if lang else None)
    return render_template('index.html', results=results, query=query)

@app.route('/api/search')
def api_search():
    query = request.args.get('q', '').strip()
    lang = request.args.get('lang', '').strip() # Flutter app se language parameter
    
    if not query:
        return jsonify({"results": [], "query": query})
        
    results = get_search_results(query, lang if lang else None)
    return jsonify({"results": results, "query": query})

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)