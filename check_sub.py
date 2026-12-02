"""Aday subreddit'leri listeye eklemeden önce dene: günde kaç metin postu var, ne konuşuluyor?

Kullanım:  python check_sub.py Dentistry nursing photography
"""
import sys
import time

from collectors import reddit

sys.stdout.reconfigure(encoding="utf-8")
for sub in sys.argv[1:]:
    try:
        posts = reddit.fetch_subreddit(sub)   # son 24 saat, en çok yorumlananlar önce
    except Exception as e:
        print(f"\nr/{sub}: HATA -> {e}")
        continue
    print(f"\n=== r/{sub}: son 24 saatte {len(posts)} metin postu ===")
    for p in posts[:8]:
        print(f"  ({p['num_comments']:>3} yorum) {p['title'][:90]}")
    time.sleep(1)   # servisi yorma
