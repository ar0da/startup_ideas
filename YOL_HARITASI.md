# Startup Fikir Sistemi — Yol Haritası

Amaç: Her gün internetten (HN, Reddit, Product Hunt...) veri toplayan, 10 startup fikri üretip
Telegram'dan gönderen ve benim puan/yorumlarıma göre her gün daha iyi fikirler getiren,
bedava çalışan bir sistem. Yaparken öğreniyorum.

## Mimari (son hali)

```
[Toplayıcılar] -> [SQLite] -> [Ollama: filtrele + acı noktası çıkar]
      -> [Exchange API: 30 fikir üret -> puanla -> en iyi 10]
      -> [Telegram: bana gönder] -> [Benim puan + yorumum]
      -> [Zevk profili + embedding sıralama] -> ertesi günün prompt'u
```

- **Lokal (bedava):** Ollama (qwen3.5:4b), nomic-embed-text, SQLite
- **API (20$ kredi, inference.ai.exchange):** geliştirmede DeepSeek V4.1 Flash (free), üretimde Kimi K3.1 Pro
- **Donanım:** i7 13. nesil, 32 GB RAM, RTX 4050 (6 GB VRAM)

---

## Aşama 1 — Ollama ile tanışma
**Öğreneceğim:** Lokal LLM sunucusu, HTTP API, JSON

- [x] ollama.com'dan Windows sürümünü kur
- [x] `ollama pull qwen3.5:4b` (ad değiştiyse ollama.com/library'ye bak)
- [x] `ollama run qwen3.5:4b` ile terminalden konuş, `/bye` ile çık
- [x] `ollama ps` ile GPU'da çalıştığını kontrol et
- [x] curl ile API'ye istek at, dönen JSON'da cevabın hangi alanda olduğunu bul:
  ```
  curl.exe http://localhost:11434/api/chat -d "{\"model\":\"qwen3.5:4b\",\"stream\":false,\"messages\":[{\"role\":\"user\",\"content\":\"merhaba\"}]}"
  ```
- [x] `pip install requests`
- [x] `ask.py` yaz: soru al, Ollama'ya gönder, cevabı yazdır (iskelet aşağıda)
- [x] Bonus: `system` mesajı ekle ("Sen bir startup analistisin, kısa cevap ver"), farkı gözlemle
- [x] Cevapta `<think>` çıkarsa payload'a `"think": False` ekle

```python
import requests

URL = "http://localhost:11434/api/chat"

def ask(prompt):
    payload = {
        # TODO: model, stream ve messages alanlarını curl'deki gibi doldur
    }
    r = requests.post(URL, json=payload)
    data = r.json()
    # TODO: cevabı JSON'dan çek ve return et

if __name__ == "__main__":
    print(ask(input("Soru: ")))
```

**Bitti sayılır:** `python ask.py` çalışıyor ve cevap veriyor. -> `git commit`

---

## Aşama 2 — İlk toplayıcı (Hacker News)
**Öğreneceğim:** Dış API çağırmak, SQLite, tekrar eden kaydı engellemek

- [x] HN Algolia API'yi tarayıcıda dene: `https://hn.algolia.com/api/v1/search_by_date?tags=story`
- [x] Son 24 saatin postlarını çeken `collectors/hn.py` (points>=3 filtresi, 1000 sınırı uyarısı)
- [x] `db.py`: `posts` tablosu (id, source, title, text, url, score, num_comments, is_ask, created_at, collected_at)
- [x] Aynı post iki kez kaydedilmesin (PRIMARY KEY + upsert: varsa puan/yorum güncellenir)
- [x] "Ask HN" ve yorumları yüksek olan postlara öncelik ver (`top_posts()` — Aşama 3'te skorla iyileştirilecek)

**Bitti sayılır:** Script'i iki kez çalıştırınca kayıt sayısı ikiye katlanmıyor.

---

## Aşama 3 — Özetleme ve acı noktası çıkarma (Ollama)
**Öğreneceğim:** Prompt yazmak, LLM'den yapılandırılmış (JSON) çıktı almak

- [x] Her post için Ollama'ya sor: "Burada çözülmemiş bir problem / şikayet var mı?" (`pipeline/extract.py`)
- [x] Cevabı JSON şemasıyla al (Ollama `format` parametresi) — alan sırası önemli: karar (`has_problem`) en sonda
- [x] `pain_points` tablosu (post_id, has_problem, problem, who_has_it, intensity 1-5)
- [x] Bozuk JSON gelirse yakala ve tekrar dene (3 deneme, olmazsa atla)

> Not: HN'de verim düşük (110 postta 8 problem = %7). Reddit toplayıcısı öne çekildi: 100 postta 69 problem (%69).

### Ara aşama — Reddit toplayıcısı (Aşama 7'den öne çekildi)
- [x] reddit.com JSON ve RSS -> giriş yapmamış istekler engelli (403, `reason=lor2`)
- [x] Resmi API -> yeni uygulama açılamıyor ("max clients reached", onaya bağlı)
- [x] `collectors/reddit.py`: Arctic Shift arşivi (anahtarsız), sayfalama + retry, silinmiş postları atla
- [x] `extract.py --source reddit` ile kaynak bazında analiz
- Bilinen sorunlar: intensity hep 4-5 (küçük model ölçeği kullanamıyor), reklam postları sızıyor -> Aşama 4'te eleştirmen adımı

**Bitti sayılır:** 100 posttan anlamlı bir acı noktası listesi çıkıyor.

---

## Aşama 4 — Fikir üretimi (Exchange API)
**Öğreneceğim:** OpenAI SDK, `.env` ile API key saklamak, iki aşamalı prompt (üret -> eleştir)

- [x] `pip install openai python-dotenv` (önce `python -m ensurepip` ile pip onarıldı)
- [x] `.env` dosyası: `EXCHANGE_API_KEY`, `EXCHANGE_BASE_URL`, `EXCHANGE_MODEL` (`check_api.py` ile test)
- [x] Geliştirirken `deepseek-v4.1-flash` kullan (üretim adayı: `kimi-k3.1-pro`)
- [x] Acı noktalarından 30 fikir üret (+ iş türü, dar niş, rakip, fark, MVP, ilk 10 müşteri)
- [x] İkinci çağrı: eleştirmen 4 alt kriter (problem/ödeme/fark/yapılabilirlik, 1-5), Python toplar ve en iyi 10'u seçer
- [x] `ideas` tablosu (şema değişti -> DROP + yeniden oluştur)
- [x] Fallback: `EXCHANGE_FALLBACK_MODEL` (kodu var, henüz test edilmedi)

> Değerlendirme: Prompt iyileştirmesi fikirlerin BİÇİMİNİ düzeltti, KALİTESİNİ değil.
> Kök neden: tek cümlelik izole acı noktası -> en bariz çözüm -> rekabet yüksek.

### Ara aşama — Kümeleme ve derin üretim (Aşama 6'dan embedding öne çekildi)
**Öğreneceğim:** Embedding, cosine similarity, kümeleme (clustering)

- [x] Ollama `nomic-embed-text` ile her acı noktasının embedding'ini al ve sakla (`pain_embeddings`, önbellek)
- [x] Cosine similarity ile benzer acı noktalarını grupla (`pipeline/cluster.py`, açgözlü merkez kümeleme)
- [x] Kümeleri boyuta (kaç post, kaç farklı kaynak) göre sırala -> tekrar eden sinyal
  - Kalibrasyon: 0.75 = konu kümeleri ("kara delik"), 0.86 = %80 tekil, **0.80 = problem alanları** ✓
  - Embedding'e sadece `problem` metni (who_has_it eklenince kitleye göre grupluyordu); crosspost tekrarları elenir
  - Not: nomic-embed-text Türkçe anlamıyor (TR/EN aynı cümle 0.58 = alakasız seviyesi)
- [x] En güçlü 5 küme için postların ham metniyle derin fikir üret (`generate.py` v3)
  - Üretici: deepseek-v4.1-flash (küme başına 0-2 fikir + 3 riskli varsayım/deney + neden yapmamalı + güven)
  - Eleştirmen: kimi-k3.1-pro (`EXCHANGE_CRITIC_MODEL`) -> puanlar 9-15 arası yayıldı, eleştiriler bilgili
  - Sonuç: kalite GERÇEKTEN arttı (ham metindeki detaylar fikre dönüşüyor)
  - Maliyet: Flash ~$0.0005 + Kimi ~$0.011 = ~$0.012/çalıştırma -> her gün bile ~$0.35/ay
  - Üretim şimdilik haftalık: sebep para değil, tekrar engeli (Aşama 6) yokken her gün benzer fikirler gelir

**Bitti sayılır:** Tek komutla o günün 10 fikri DB'ye yazılıyor.

---

## Aşama 5 — Telegram botu
**Öğreneceğim:** Bot API, kullanıcıdan veri almak

- [x] @BotFather'dan bot oluştur, token'ı `.env`'e koy (`telegram_setup.py` ile chat_id bulundu)
- [x] Fikirleri tek tek mesaj olarak gönder, her mesajın altında 1-5 butonları olsun (`bot.py send`)
- [x] Butona basınca puanı `feedback` tablosuna yaz (`bot.py listen`, long polling)
- [x] Mesaja cevap (reply) olarak yazılan yorumu da kaydet (`ideas.tg_message_id` -> ALTER TABLE migration)
  - Hata dersi: "zehirli mesaj" -> offset işlemeden ÖNCE ilerletilir (at-most-once)
  - İlk bulgu: eleştirmenin 1. sıradaki fikri (15/20) benden 1/5 aldı -> Aşama 6'nın sebebi

**Bitti sayılır:** Telefondan puan verince DB'de görünüyor.

---

## Aşama 6 — Öğrenme döngüsü
**Öğreneceğim:** Embedding, cosine similarity (Pattern Recognition dersiyle bağlantılı)

- [x] `ollama pull nomic-embed-text`
- [x] Kurucu profili -> eleştirmende 5. kriter "fit" (KURUCU_PROFILI.md, gitignore'da; bağımsız puan = halo yok)
  - Bulgu: fit "yapabilir miyim"i ölçüyor, "sever miyim"i değil (SignalBoard fit 4, benden 1) -> zevk profili ayrıca lazım
- [x] Çeşitli küme seçimi (MMR): çekirdeği seçilmişe >= 0.76 benzeyen "kardeş" küme atlanır
- [x] Acı noktası türü (`pipeline/classify.py`): tool / skill / bug / other -> üretime sadece `tool` girer
  - Ölçüm: r/SaaS %35 tool, %59 skill ("ilk kullanıcı testini yapmıyorlar" = öğrenince çözülür)
  - Eleştirmene DIY kuralı: şablon/rehber/hafta sonu öğrenmeyle çözülüyorsa pay <= 2
- [ ] Her fikrin embedding'ini hesapla ve sakla
- [ ] Haftalık "zevk profili": LLM yorumlarımdan "Arda neyi sever/sevmez" metni yazsın
- [ ] Prompt'a zevk profilini ve en yüksek puanlı 5 fikri ekle
- [ ] Sıralama: beğendiklerime benzer + eski fikirlere çok benzemeyen (tekrar engeli)

**Bitti sayılır:** 2 hafta sonra ortalama puanlar yükseliyor (grafikle kontrol et).

---

## Aşama 7 — Otomasyon
**Öğreneceğim:** Zamanlama, loglama, hata yönetimi

- [ ] `run_daily.py`: topla -> özetle -> üret -> gönder
  - Kısmen: topla -> extract -> embedding hazır (Tee log, adım bazlı hata izolasyonu). Üret+gönder haftalık/elle.
  - HN filtresi: sadece Ask HN / 10+ yorum (ölçüm: %10 verim vs diğerleri %1.7)
  - Kümeleme leader'a çevrildi: 309 noktada ortalama merkez yine "kara delik" yaptı
- [x] Windows Görev Zamanlayıcı (`setup_tasks.ps1`, pythonw = penceresiz):
  - StartupFikir-Gunluk 04:00 (topla -> extract -> classify -> embed), WakeToRun + StartWhenAvailable, limit 4 saat
  - StartupFikir-Fikirler 3 günde bir 09:00 (`run_daily.py ideas`: üret + Telegram)
  - StartupFikir-Bot: girişte `bot.py listen` (logs/bot.log)
  - Uyandırma sadece prizdeyken açık (pilde kapalı, bilerek)
- [x] Kaynaklar 99 subreddit'e çıktı (b2b 51 / app 32 / crypto 16), subreddit başına günde max 20 post
  - Adaylar `check_sub.py` ile ölçüldü (günde >= ~3 metin postu)
- [x] **3 günlük test (2026-12-06):** subreddit karnesi (post sayısı, tool %, kümeye katkı) -> zayıfları at
  - `karne.py` -> `karne.csv`; 6 subreddit atıldı (93 kaldı: b2b 47 / app 32 / crypto 14)
  - Düşük dert oranlı kalabalıklar (Bitcoin, CryptoCurrency, gardening...) bilinçli tutuldu
- [x] Arctic Shift 422 hataları: 2026-12-07'de 9 subreddit'ten hiç veri gelmedi. Düzeltme (959e8b5) 2026-12-14'te doğrulandı: 107 deneme 422 aldı, 4 sub ikinci turda kurtarıldı, veri gelmeyen sub yok.
  - Düzeltme (2026-12-09): artan bekleme 5/15/45 sn + düşenlere 60 sn sonra ikinci tur + hata gövdesi loglanıyor. Gece logunda doğrula, sonra işaretle.
- [ ] App ve crypto hatlarına özel eleştirmen kriterleri + `--track` + Telegram etiketi
- [ ] `data.db` yedeği (OneDrive) — tek kopya bu bilgisayarda
- [ ] Hackathon modu: `hackathon.py "<tema>"` -> temaya embedding araması + hackathon eleştirmeni (48 saat, blockchain gerekli mi, demo, sponsor uyumu) + web3 geliştirici kaynakları (Solana StackExchange, GitHub issues)
- [ ] Log dosyası + hata olursa Telegram'dan bana uyarı
- [ ] Ek kaynaklar: Reddit RSS (`r/SaaS/.rss` vb.), Product Hunt RSS, GitHub Trending

**Bitti sayılır:** Bir hafta boyunca bilgisayara dokunmadan her sabah fikir geliyor.

---

## Proje yapısı (hedef)
```
startup-fikir-sistemi/
├── CLAUDE.md
├── YOL_HARITASI.md
├── .env            (git'e girmez)
├── .gitignore
├── ask.py          (aşama 1)
├── db.py
├── collectors/     (hn.py, reddit.py, producthunt.py)
├── pipeline/       (extract.py, generate.py, rank.py)
├── bot.py
└── run_daily.py
```

## Kurallar
- Her aşama bitince `git commit`. GitHub'a (ar0da) push.
- Takılınca önce hata mesajını oku, sonra ipucu iste — direkt çözüm değil.
- API key'leri asla koda yazma.
