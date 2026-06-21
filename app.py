# app.py
from flask import Flask, render_template, request
import sqlite3
import re
import math

app = Flask(__name__)
STOP_WORDS = set(["the", "is", "at", "which", "on", "and", "a", "an", "to", "in", "of", "for", "with", "as", "by", "from", "it", "this", "that"])

def clean_text(text):
    text = text.lower()
    return [w for w in re.findall(r'\b[a-z]{2,20}\b', text) if w not in STOP_WORDS]

@app.route('/')
def home():
    return render_template('index.html')

@app.route('/search')
def search():
    query = request.args.get('q', '').strip()
    if not query: return render_template('index.html', results=[], query=query)
    
    query_words = clean_text(query)
    if not query_words: return render_template('index.html', results=[], query=query)

    conn = sqlite3.connect('search_engine.db')
    c = conn.cursor()
    
    # Total pages database me kitne hain (IDF calculation ke liye)
    c.execute("SELECT COUNT(*) FROM pages")
    total_docs = c.fetchone()[0]
    
    if total_docs == 0:
        return render_template('index.html', results=[], query=query)

    scores = {} # URL: Total TF-IDF Score
    page_data = {} # URL: Title

    for word in query_words:
        # Kitne pages me yeh word aaya hai?
        c.execute("SELECT COUNT(*) FROM word_index WHERE word = ?", (word,))
        doc_freq = c.fetchone()[0]
        
        if doc_freq == 0: continue
            
        # IDF Math Formula (log base 10)
        idf = math.log10(total_docs / doc_freq)
        
        # Un saare pages ka data laao jisme yeh word hai
        c.execute("""
            SELECT w.url, w.count, p.title, p.total_words 
            FROM word_index w 
            JOIN pages p ON w.url = p.url 
            WHERE w.word = ?
        """, (word,))
        
        for row in c.fetchall():
            url, word_count, title, total_words = row
            page_data[url] = title
            
            # TF Math Formula
            tf = word_count / total_words
            
            # TF-IDF Score
            tfidf_score = tf * idf
            scores[url] = scores.get(url, 0) + tfidf_score

    conn.close()
    
    # Sort results highest score to lowest
    sorted_results = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:20]
    
    final_results = [{"url": url, "title": page_data[url], "score": round(score, 4)} for url, score in sorted_results]
        
    return render_template('index.html', results=final_results, query=query)

if __name__ == '__main__':
    app.run(debug=True, port=5000)