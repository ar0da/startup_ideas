"""Aşama 2: Hacker News'ten son 24 saatin postlarını çek.

Akış:  Algolia API (HTTP GET) -> JSON -> "hits" listesi -> bizim formatımıza çevir -> liste
"""
import time
import requests

URL = "https://hn.algolia.com/api/v1/search_by_date"


def fetch_posts(hours=24, min_points=3):
    # Şu anki Unix zamanından 24 saat (saniye cinsinden) geri git
    since = int(time.time()) - hours * 3600

    params = {
        "tags": "story",  # sadece postlar, yorumlar değil
        # Filtreyi sunucu yapsın. Virgül = VE: son 24 saat VE en az 3 puan
        "numericFilters": f"created_at_i>{since},points>={min_points}",
        "hitsPerPage": 1000,  # Algolia'nın üst sınırı; 1000 gelirse veri kesilmiş demektir
    }
    # params=... -> requests bunu URL'nin sonuna ?tags=story&... olarak ekler
    r = requests.get(URL, params=params, timeout=30)
    r.raise_for_status()
    hits = r.json()["hits"]

    posts = []
    for h in hits:
        # HN'nin alan adlarını bizim tablo sütunlarımıza çeviriyoruz
        posts.append({
            "id": "hn_" + h["objectID"],      # ön ek: ileride Reddit id'leriyle çakışmasın
            "source": "hn",
            "title": h.get("title") or "",
            "text": h.get("story_text") or "",  # .get(): alan yoksa hata yerine None
            "url": h.get("url") or "",
            "score": h.get("points") or 0,
            "num_comments": h.get("num_comments") or 0,
            "is_ask": "ask_hn" in h.get("_tags", []),
            "created_at": h["created_at_i"],
        })
    return posts


if __name__ == "__main__":
    posts = fetch_posts()
    print(f"Son 24 saatte {len(posts)} post geldi.")
    if len(posts) == 1000:
        print("UYARI: 1000 sınırına dayandı, bazı postlar kesilmiş olabilir.")
    print()

    # En çok yorum alan 5 postu göster (yorum = tartışma = potansiyel acı noktası)
    top = sorted(posts, key=lambda p: p["num_comments"], reverse=True)[:5]
    for p in top:
        etiket = "[ASK] " if p["is_ask"] else ""
        print(f"{p['num_comments']:>4} yorum | {p['score']:>4} puan | {etiket}{p['title']}")
