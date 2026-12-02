"""Reddit'ten son 24 saatin metin postlarını çek (Arctic Shift arşivi üzerinden).

Akış:  Arctic Shift API (HTTP GET) -> "data" listesi -> hn.py ile AYNI formata çevir -> liste

Neden Arctic Shift? Reddit giriş yapmamış istekleri engelliyor (403, reason=lor2),
yeni API uygulaması açmak da onaya bağlı ("max clients reached"). Arctic Shift,
Reddit postlarını arşivleyen ücretsiz bir servis; anahtar gerektirmiyor.
"""
import time
import requests

# İnsanların işleriyle ilgili dert anlattığı subreddit'ler (istediğin gibi değiştir)
# (r/freelance çıkarıldı: postların hepsi moderatörce silinmiş "[removed]" geliyordu)
# (r/restaurateur denendi: günde ~1 post, eklenmedi)
TRACKS = {
    # İş dünyası: kendi iş akışı ve BÜTÇESİ olan insanlar
    "b2b": ["smallbusiness", "SaaS", "ecommerce", "Entrepreneur", "sysadmin",
            "Accounting", "Bookkeeping", "Teachers", "sales", "Construction",
            "realtors", "PropertyManagement", "msp"],
    # Tüketici / app: günlük hayat dertleri + açık "keşke şöyle bir app olsa" talepleri
    "app": ["ADHD", "personalfinance", "getdisciplined", "studying", "productivity",
            "AppIdeas", "SomebodyMakeThis"],
}
SUBREDDITS = [s for subs in TRACKS.values() for s in subs]
MAX_PER_SUB = 40   # günde subreddit başına en fazla: kalabalık topluluklar kümeleri domine etmesin
MAX_RETRIES = 3
MAX_PAGES = 5   # sonsuz döngüye karşı güvenlik: en fazla 500 post / subreddit

URL = "https://arctic-shift.photon-reddit.com/api/posts/search"
HEADERS = {"User-Agent": "python:idea-collector:v0.1"}

SKIP_TEXTS = {"", "[removed]", "[deleted]"}   # silinmiş ya da metinsiz postlar


def get_page(params):
    # Ücretsiz servis bazen geçici hata veriyor (422, 5xx) -> birkaç kez dene
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            r = requests.get(URL, params=params, headers=HEADERS, timeout=30)
            r.raise_for_status()
            return r.json()["data"]   # HN: "hits", Reddit: "data.children", burada: "data"
        except requests.RequestException as e:
            if attempt == MAX_RETRIES:
                raise   # son deneme de olmadı -> hatayı yukarı (fetch_posts'a) ilet
            print(f"   ! deneme {attempt}/{MAX_RETRIES} başarısız, tekrar: {e}")
            time.sleep(3)


def fetch_subreddit(sub, hours=24):
    since = int(time.time()) - hours * 3600
    params = {
        "subreddit": sub,
        "after": since,      # HN'deki created_at_i filtresinin karşılığı
        "limit": 100,        # servisin tek istekteki üst sınırı
        "sort": "desc",      # en yeniler önce
    }

    # Sayfalama: 100 gelirse, en eski postun tarihinden "öncekileri" iste
    items = []
    for _ in range(MAX_PAGES):
        page = get_page(params)
        items += page
        if len(page) < 100:
            break   # 24 saatin başına ulaştık
        params["before"] = page[-1]["created_utc"]   # sort=desc -> son eleman en eskisi
        time.sleep(1)

    posts = []
    for d in items:
        text = (d.get("selftext") or "").strip()
        if text in SKIP_TEXTS or d.get("stickied"):
            continue   # silinmiş, link postu ya da moderatör duyurusu
        # hn.py ile birebir aynı anahtarlar -> db.py hangi kaynaktan geldiğini bilmek zorunda değil
        posts.append({
            "id": "rd_" + d["id"],
            "source": "reddit/" + sub,
            "title": d["title"],
            "text": text,
            "url": "https://www.reddit.com" + d["permalink"],
            "score": d.get("score") or 0,              # arşivlendiği andaki değer (genelde düşük)
            "num_comments": d.get("num_comments") or 0,
            "is_ask": True,                            # sadece metin postları kaldı = derdini anlatan biri
            "created_at": int(d["created_utc"]),
        })
    # Dengeleme: en çok tartışılan (yorum) MAX_PER_SUB post. r/SaaS tek başına %33'tü -> tekrarlamasın.
    posts.sort(key=lambda p: p["num_comments"], reverse=True)
    return posts[:MAX_PER_SUB]


def fetch_posts():
    all_posts = []
    for sub in SUBREDDITS:
        try:
            posts = fetch_subreddit(sub)
            print(f"r/{sub}: {len(posts)} metin postu")
            all_posts += posts
        except requests.RequestException as e:
            # Bir subreddit hata verirse diğerlerine devam et, program durmasın
            print(f"r/{sub}: HATA -> {e}")
        time.sleep(1)   # servisi yormamak için istekler arası bekle (rate limit)
    return all_posts


if __name__ == "__main__":
    posts = fetch_posts()
    print(f"\nToplam {len(posts)} post.\n")

    for p in posts[:5]:
        print(f"{p['source']:<22} | {p['title'][:70]}")
