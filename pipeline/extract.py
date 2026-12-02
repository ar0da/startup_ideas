"""Aşama 3: Her posttan acı noktası (pain point) çıkar - Ollama + JSON şeması.

Akış:  db (analiz edilmemiş postlar) -> temizle -> Ollama (format=şema) -> JSON -> doğrula
       -> pain_points tablosu

Çalıştırma (proje klasöründen):  python -m pipeline.extract 10
"""
import html
import json
import re
import sys

import requests

import db

URL = "http://localhost:11434/api/chat"
MODEL = "qwen3.5:4b"
MAX_RETRIES = 3

# Alan SIRASI önemli: model soldan sağa yazar. has_problem en başta olunca
# hiç düşünmeden "hayır" diyordu. Önce analizi yazdırıp kararı en sona koyuyoruz.
SCHEMA = {
    "type": "object",
    "properties": {
        "problem":     {"type": "string"},
        "who_has_it":  {"type": "string"},
        "intensity":   {"type": "integer", "minimum": 1, "maximum": 5},
        "has_problem": {"type": "boolean"},
    },
    "required": ["problem", "who_has_it", "intensity", "has_problem"],
}

# İkinci denemede düzelttiğimiz prompt
SYSTEM = (
    "You analyze Hacker News posts to find unsolved problems or complaints that a startup "
    "could solve. Use ONLY information stated in the post, do not invent details.\n"
    "A person asking for help, advice or a better tool usually HAS a problem. "
    "News, announcements, job threads and casual discussions usually do NOT.\n"
    "Fields (fill in this order):\n"
    "- problem: one sentence, the pain itself. Write 'none' if there is no problem.\n"
    "- who_has_it: the people who SUFFER from the problem (e.g. 'open-source maintainers'), "
    "NOT who could solve it. Write 'none' if there is no problem.\n"
    "- intensity: 1 = minor annoyance, 5 = people would pay to fix it.\n"
    "- has_problem: true if you found a real problem above, otherwise false."
)


def clean(text):
    # HN metni HTML: <p>, <a> etiketlerini sil, &#x27; gibi kodları ' karakterine çevir
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text)
    return text.strip()[:2000]   # çok uzun metin = yavaş ve gereksiz


def analyze(post):
    content = f"Title: {post['title']}\nText: {clean(post['text']) or '(no text, only title)'}"
    payload = {
        "model": MODEL,
        "stream": False,
        "think": False,
        "format": SCHEMA,                  # modeli bu şemaya uymaya zorla
        "options": {"temperature": 0},     # aynı girdi -> aynı cevap
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": content},
        ],
    }

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            r = requests.post(URL, json=payload, timeout=120)
            r.raise_for_status()
            # İki katmanlı JSON: önce Ollama'nın cevabı, sonra content içindeki bizim JSON
            result = json.loads(r.json()["message"]["content"])
            # Şema biçimi zorlar ama yine de kontrol edelim (eksik alan, aralık dışı sayı)
            if not 1 <= int(result["intensity"]) <= 5:
                raise ValueError(f"intensity aralık dışı: {result['intensity']}")
            return result
        except (json.JSONDecodeError, KeyError, ValueError, requests.RequestException) as e:
            print(f"   ! deneme {attempt}/{MAX_RETRIES} başarısız: {e}")
    return None   # 3 denemede de olmadı -> bu postu atla


def main(limit=None, source=None):
    db.init_db()
    posts = db.unanalyzed_posts(limit, source)
    print(f"{len(posts)} post analiz edilecek.\n")

    found = 0
    for i, post in enumerate(posts, 1):
        result = analyze(post)
        if result is None:
            print(f"[{i}/{len(posts)}] ATLANDI: {post['title']}")
            continue   # kaydetmiyoruz -> bir sonraki çalıştırmada tekrar denenir
        db.save_pain_point(post["id"], result)
        if result["has_problem"]:
            found += 1
            print(f"[{i}/{len(posts)}] ({result['intensity']}) {result['problem']}")
        else:
            print(f"[{i}/{len(posts)}] -   {post['title']}")

    print(f"\nBitti: {found}/{len(posts)} postta problem bulundu.")


if __name__ == "__main__":
    # Windows konsolu cp1254 kullanıyor; emoji (🚀) gibi karakterlerde print çöküyordu.
    # Çıktıyı UTF-8'e zorla -> hem çökme biter hem Türkçe karakterler düzgün görünür.
    sys.stdout.reconfigure(encoding="utf-8")

    # python -m pipeline.extract 10          -> sadece 10 post işle
    # python -m pipeline.extract 10 --reset  -> önce eski analizleri sil (prompt denerken)
    # python -m pipeline.extract 100 --source reddit -> sadece Reddit postları
    args = sys.argv[1:]
    source = None
    if "--source" in args:
        i = args.index("--source")
        source = args[i + 1]
        del args[i:i + 2]
    if "--reset" in args:
        db.init_db()
        with db.connect() as conn:
            conn.execute("DELETE FROM pain_points")
        print("Eski analizler silindi.")
        args.remove("--reset")
    main(int(args[0]) if args else None, source)
