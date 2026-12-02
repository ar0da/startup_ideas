"""Ara aşama: Benzer acı noktalarını embedding + cosine similarity ile grupla.

Akış:  pain_points (has_problem=1) -> embedding'i olmayanları Ollama'ya gönder -> pain_embeddings
       -> açgözlü (greedy) kümeleme: her noktayı en yakın küme merkezine ekle ya da yeni küme aç
       -> kümeleri büyüklüğe göre sırala -> ekrana yaz

Çalıştırma:  python -m pipeline.cluster 0.75     (sayı = benzerlik eşiği)
"""
import json
import math
import sys

import requests

import db

URL = "http://localhost:11434/api/embed"
BATCH = 50   # tek istekte kaç metin


def embed(texts):
    payload = {"model": "nomic-embed-text", "input": ["clustering: " + t for t in texts]}
    r = requests.post(URL, json=payload, timeout=120)
    r.raise_for_status()
    return r.json()["embeddings"]


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def mean(vectors):
    # Küme merkezi (centroid): her boyutun ortalaması
    n = len(vectors)
    return [sum(col) / n for col in zip(*vectors)]


def load_points(types=None, sources=None):
    """Acı noktalarını yükle; embedding'i eksik olanları hesaplayıp önbelleğe yaz.
    types verilirse (ör. ("tool",)) sadece o türdeki acı noktaları (classify.py)."""
    sql = """
        SELECT pp.post_id, pp.problem, pp.who_has_it, pp.intensity, p.source, p.title,
               p.text, p.url, e.vector
        FROM pain_points pp
        JOIN posts p ON p.id = pp.post_id
        LEFT JOIN pain_embeddings e ON e.post_id = pp.post_id   -- yoksa vector = NULL
        WHERE pp.has_problem = 1
    """
    params = []
    if types:
        sql += f" AND pp.pain_type IN ({','.join('?' * len(types))})"   # IN (?, ?) yer tutucuları
        params = list(types)
    if sources:   # sadece bu kaynaklar (ör. app subreddit'leri şimdilik fikir üretimine girmesin)
        sql += f" AND p.source IN ({','.join('?' * len(sources))})"
        params += list(sources)
    with db.connect() as conn:
        rows = conn.execute(sql, params).fetchall()

    # Crosspost: aynı kişi aynı metni birden fazla subreddit'e atmış -> tek say
    seen, points = set(), []
    for r in rows:
        if r["problem"] not in seen:
            seen.add(r["problem"])
            points.append(dict(r))

    missing = [p for p in points if p["vector"] is None]
    print(f"{len(points)} acı noktası, {len(missing)} tanesinin embedding'i hesaplanacak.")

    # Eksikleri 50'şerli gruplar hâlinde hesapla (tek tek istek atmaktan çok daha hızlı)
    for start in range(0, len(missing), BATCH):
        chunk = missing[start:start + BATCH]
        # Sadece problem metni: "who_has_it" eklenince kitleye göre gruplanıyordu
        vectors = embed([p["problem"] for p in chunk])
        with db.connect() as conn:
            for p, v in zip(chunk, vectors):
                p["vector"] = v
                conn.execute("INSERT OR REPLACE INTO pain_embeddings VALUES (?, ?)",
                             (p["post_id"], json.dumps(v)))   # liste -> JSON metni

    # Önbellekten gelenler JSON metni; listeye çevir
    for p in points:
        if isinstance(p["vector"], str):
            p["vector"] = json.loads(p["vector"])
    return points


def cluster(points, threshold):
    """Lider kümeleme: sırayla gez, en yakın çekirdeğe benzerlik eşiği geçiyorsa oraya, yoksa
    bu nokta yeni bir kümenin çekirdeği olur."""
    clusters = []   # her küme: {"members": [...], "center": [...]}
    # Şiddetli olanlardan başla -> güçlü problemler küme "çekirdeği" olsun
    for p in sorted(points, key=lambda p: -p["intensity"]):
        best, best_sim = None, -1
        for c in clusters:
            sim = cosine(p["vector"], c["center"])
            if sim > best_sim:
                best, best_sim = c, sim
        if best is not None and best_sim >= threshold:
            best["members"].append(p)
            # Merkezi GÜNCELLEMİYORUZ (leader clustering): merkez = ilk üye (çekirdek) kalır.
            # Ortalama alınca veri büyüdükçe merkez genelleşip her şeyi çekiyordu ("kara delik":
            # 309 noktada 42'lik karışık kümeler). Sabit çekirdek -> küme konusundan sapamaz.
        else:
            clusters.append({"members": [p], "center": p["vector"]})
    return clusters


def build_clusters(threshold=0.80, types=None, sources=None):
    """Başka dosyalar (generate.py) bunu çağırır: sıralanmış küme listesi döndürür."""
    db.init_db()
    db.migrate()
    points = load_points(types, sources)
    clusters = cluster(points, threshold)

    # Güç sıralaması: önce kaç post, sonra kaç FARKLI kaynak (aynı derdi farklı topluluklar yaşıyorsa daha güçlü)
    for c in clusters:
        c["sources"] = {m["source"] for m in c["members"]}
    clusters.sort(key=lambda c: (len(c["members"]), len(c["sources"])), reverse=True)
    return clusters


def main(threshold, types=None):
    clusters = build_clusters(threshold, types)

    sizes = [len(c["members"]) for c in clusters]
    print(f"\nEşik {threshold}: {len(clusters)} küme | "
          f"tekil (1 elemanlı): {sizes.count(1)} | en büyük: {max(sizes)}\n")

    for i, c in enumerate(clusters[:8], 1):
        srcs = ", ".join(sorted(s.replace("reddit/", "r/") for s in c["sources"]))
        print(f"=== Küme {i}: {len(c['members'])} post | {srcs}")
        for m in c["members"][:6]:   # en fazla 6 örnek göster
            print(f"   ({m['intensity']}) {m['problem'][:110]}")
        if len(c["members"]) > 6:
            print(f"   ... +{len(c['members']) - 6} tane daha")
        print()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if "--reembed" in args:
        # Embedding'e giden metin değişince önbellek eskir -> sil, baştan hesapla
        db.init_db()
        with db.connect() as conn:
            conn.execute("DELETE FROM pain_embeddings")
        print("Embedding önbelleği silindi.")
        args.remove("--reembed")
    types = None
    if "--tool" in args:   # sadece ürün fırsatı olan acı noktaları (generate.py'nin gördüğü)
        types = ("tool",)
        args.remove("--tool")
    main(float(args[0]) if args else 0.80, types)
