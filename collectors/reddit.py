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
# (denendi, günde ~0-2 post: restaurateur, lawyers, RealEstateInvesting, warehouse, logistics,
#  freelanceWriters, agency, ExperiencedDevs, ethdev, ethereum, web3, NFT, ethstaker...)
# 3 günlük deneme listesi (2026-12-03): hepsi günde >= ~3 metin postu ölçüldü (check_sub.py).
# Sonra fikir/tool oranı yüksek olanlar kalır, gerisi atılır.
# Karne (2026-12-08, karne.py) sonrası atıldı: Entrepreneur (günde <1 post), supplychain, Chefit,
#  PPC, Trezor, cryptotax (kümeye 0 katkı). Düşük dert oranlı ama kalabalık olanlar (Bitcoin,
#  CryptoCurrency, gardening, cats...) bilinçli olarak tutuldu: nadir ama değerli bilgi yakalayabilir.
TRACKS = {
    # İş dünyası: kendi iş akışı ve BÜTÇESİ olan insanlar (meslekler + kurucular)
    "b2b": ["smallbusiness", "SaaS", "ecommerce", "sysadmin", "msp",
            "Accounting", "Bookkeeping", "sales", "realtors", "PropertyManagement", "landlord",
            "Construction", "HVAC", "electricians", "Plumbing", "Truckers", 
            "Dentistry", "nursing", "physicaltherapy", "pharmacy", "medicine", "Residency",
            "Insurance", "paralegal", "KitchenConfidential", "restaurantowners",
            "photography", "videography", "SEO", "socialmedia", "recruiting",
            "humanresources", "ProductManagement", "nonprofit", "etsy", "FulfillmentByAmazon",
            "shopify", "Teachers", "teaching", "Professors", "GradSchool", "PhD",
            "devops", "webdev", "LocalLLaMA", "AI_Agents", "ChatGPTPro"],
    # Tüketici / app: günlük hayat dertleri + açık "keşke şöyle bir app olsa" talepleri
    "app": ["ADHD", "getdisciplined", "studying", "productivity", "AppIdeas", "SomebodyMakeThis",
            "personalfinance", "povertyfinance", "budget", "Parenting", "daddit", "beyondthebump",
            "selfhosted", "homeassistant", "smarthome", "Garmin", "loseit", "languagelearning",
            "learnprogramming", "cscareerquestions", "jobs", "recruitinghell", "digitalnomad",
            "travel", "dogs", "cats", "gardening", "HomeImprovement", "DIY", "woodworking",
            "3Dprinting", "boardgames"],
    # Kripto: kullanıcı dertleri (cüzdan, borsa, vergi, güvenlik) + trader araçları
    "crypto": ["CryptoCurrency", "Bitcoin", "solana", "defi", "CryptoMarkets", "BitcoinBeginners",
               "CryptoHelp", "CryptoTechnology", "Metamask", "ledgerwallet", "Coinbase",
               "binance", "Daytrading", "algotrading"],
}
SUBREDDITS = [s for subs in TRACKS.values() for s in subs]
# Günde subreddit başına en fazla: kalabalıklar domine etmesin + gece extract süresi
# (~3.8 sn/post, 100 subreddit x 20 = en fazla ~2000 post ama çoğu daha az -> ~1-1.5 saat)
MAX_PER_SUB = 20
MAX_RETRIES = 4   # 3 bekleme: 5 + 15 + 45 sn
RETRY_PAUSE = 60  # ilk turda düşenler için, liste bitince bu kadar bekleyip ikinci tur
MAX_PAGES = 5   # sonsuz döngüye karşı güvenlik: en fazla 500 post / subreddit

URL = "https://arctic-shift.photon-reddit.com/api/posts/search"
HEADERS = {"User-Agent": "python:idea-collector:v0.1"}

SKIP_TEXTS = {"", "[removed]", "[deleted]"}   # silinmiş ya da metinsiz postlar


def get_page(params):
    # Ücretsiz servis gece yoğunken geçici hata veriyor (422, 429, 5xx) -> birkaç kez dene.
    # Bekleme her seferinde 3 katına çıkar (5, 15, 45 sn): "exponential backoff".
    # Yoğun sunucuya hemen tekrar sormak yerine ona toparlanma süresi veriyoruz.
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            r = requests.get(URL, params=params, headers=HEADERS, timeout=30)
            r.raise_for_status()
            return r.json()["data"]   # HN: "hits", Reddit: "data.children", burada: "data"
        except requests.RequestException as e:
            if attempt == MAX_RETRIES:
                raise   # son deneme de olmadı -> hatayı yukarı (fetch_posts'a) ilet
            # Sunucunun hata gövdesi neden reddettiğini söyler (ör. "timeout") -> loga yaz
            body = e.response.text[:150].strip() if e.response is not None else ""
            wait = 5 * 3 ** (attempt - 1)
            print(f"   ! deneme {attempt}/{MAX_RETRIES} başarısız ({e.__class__.__name__}"
                  f"{', ' + str(e.response.status_code) if e.response is not None else ''}): "
                  f"{body or e} -> {wait} sn bekle")
            time.sleep(wait)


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
    all_posts, failed = [], []
    for sub in SUBREDDITS:
        try:
            posts = fetch_subreddit(sub)
            print(f"r/{sub}: {len(posts)} metin postu")
            all_posts += posts
        except requests.RequestException as e:
            # Bir subreddit hata verirse diğerlerine devam et, program durmasın
            print(f"r/{sub}: HATA -> {e}")
            failed.append(sub)
        time.sleep(1)   # servisi yormamak için istekler arası bekle (rate limit)

    # İkinci tur: düşenleri sona bırak -> sunucu bu arada toparlanmış olabilir
    if failed:
        print(f"\n{len(failed)} subreddit düştü, {RETRY_PAUSE} sn sonra ikinci tur: {', '.join(failed)}")
        time.sleep(RETRY_PAUSE)
        still_failed = []
        for sub in failed:
            try:
                posts = fetch_subreddit(sub)
                print(f"r/{sub}: {len(posts)} metin postu (ikinci tur)")
                all_posts += posts
            except requests.RequestException as e:
                print(f"r/{sub}: HATA (ikinci tur) -> {e}")
                still_failed.append(sub)
            time.sleep(1)
        if still_failed:
            print(f"UYARI: veri gelmeyen subreddit'ler: {', '.join(still_failed)}")
    return all_posts


if __name__ == "__main__":
    posts = fetch_posts()
    print(f"\nToplam {len(posts)} post.\n")

    for p in posts[:5]:
        print(f"{p['source']:<22} | {p['title'][:70]}")
