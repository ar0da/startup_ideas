# Startup Fikir Sistemi

Her gün Hacker News ve Reddit'ten insanların gerçek şikayetlerini toplayan, bunları lokal bir
LLM ile acı noktalarına dönüştüren, benzer problemleri kümeleyip **kanıta dayalı** startup
fikirleri üreten ve Telegram'dan gönderip puanlarını toplayan bir sistem.

Neredeyse bedava çalışır: toplama, analiz ve kümeleme bilgisayarında (Ollama); sadece fikir
üretimi/eleştirisi API kullanır (~$0.012 / çalıştırma).

## Nasıl çalışır

```
[HN + Reddit] -> SQLite (posts)
   -> Ollama qwen3.5:4b: "bu postta çözülmemiş bir problem var mı?"  -> pain_points
   -> nomic-embed-text embedding + lider kümeleme: aynı derdi kaç kişi, kaç toplulukta yazmış?
   -> en güçlü 5 küme + ham post alıntıları
   -> ÜRETİCİ (ucuz model): küme başına 0-2 fikir + riskli varsayımlar/deneyler + "neden yapmamalı"
   -> ELEŞTİRMEN (güçlü model): 4 kriter x 1-5 (problem / ödeme / fark / yapılabilirlik)
   -> Telegram: fikir kartları + 1-5 butonları + reply ile yorum -> feedback tablosu
```

Neden böyle tasarlandığı ve her aşamada ne öğrenildiği: [YOL_HARITASI.md](YOL_HARITASI.md)

## Gereksinimler

- Python 3.11+
- [Ollama](https://ollama.com) (GPU önerilir; 6 GB VRAM yeterli)
- OpenAI uyumlu bir LLM API anahtarı (ör. inference.ai.exchange, OpenRouter...)
- Telegram hesabı

## Kurulum

```bash
git clone https://github.com/ar0da/startup_ideas.git
cd startup_ideas
python -m pip install -r requirements.txt

ollama pull qwen3.5:4b          # acı noktası çıkarma
ollama pull nomic-embed-text    # kümeleme için embedding
```

> Windows'ta `pip` bulunamazsa `python -m pip ...` kullan; o da "No module named pip" derse
> önce `python -m ensurepip --upgrade`.

### 1. API anahtarları

`.env.example` dosyasını `.env` olarak kopyala ve doldur. Bağlantıyı test et (kredi harcamaz):

```bash
python check_api.py
```

### 2. Telegram botu

1. Telegram'da **@BotFather** -> `/newbot` -> verilen token'ı `.env`'e `TELEGRAM_BOT_TOKEN` olarak yaz.
2. Botunu `https://t.me/<bot_kullanici_adi>` linkiyle aç ve bir mesaj gönder.
3. `python telegram_setup.py` -> çıkan `TELEGRAM_CHAT_ID=...` satırını `.env`'e ekle.

Bot yalnızca bu chat_id'den gelen mesaj ve butonları işler.

### 3. Kurucu profili (opsiyonel)

`KURUCU_PROFILI.example.md` dosyasını `KURUCU_PROFILI.md` olarak kopyala ve kendi yeteneklerin,
erişimin, ilgi alanların ve kısıtlarınla doldur. Bu dosya git'e girmez.

> Not: Profilin fikir üretimi/eleştiri prompt'larına bağlanması bir sonraki adım (Aşama 6).

## Kullanım

| Komut | Ne yapar | Süre |
|---|---|---|
| `python run_daily.py` | Topla -> acı noktası çıkar -> embedding (log: `logs/daily.log`) | 5-20 dk |
| `python -m pipeline.cluster` | Kümeleri göster (eşik: `python -m pipeline.cluster 0.80`) | saniyeler |
| `python -m pipeline.generate` | Kümelerden fikir üret + eleştir (API, ücretli) | 1-3 dk |
| `python bot.py send` | Son fikirleri Telegram'a gönder | saniyeler |
| `python bot.py listen` | Puan ve yorumları dinle (açık kalır, Ctrl+C ile dur) | sürekli |

Tipik akış: `run_daily.py` her gün, `generate` + `bot.py send` haftada bir.

> Uzun süren komutları (run_daily, listen) kendi terminal penceresinde çalıştır.

## Maliyet

| Adım | Nerede | Maliyet |
|---|---|---|
| Toplama, acı noktası, embedding, kümeleme | Lokal (Ollama) | 0 |
| Fikir üretimi (deepseek-v4.1-flash) | API | ~$0.0005 |
| Eleştiri (kimi-k3.1-pro) | API | ~$0.011 |

Model adları ve fiyatlar sağlayıcıya göre değişir; `.env`'den değiştirilebilir.

## Proje yapısı

```
collectors/   hn.py (Algolia API), reddit.py (Arctic Shift arşivi)
pipeline/     extract.py (Ollama + JSON şeması), cluster.py (embedding + kümeleme),
              generate.py (üretici + eleştirmen)
db.py         SQLite şeması, migration, sorgular
bot.py        Telegram: gönder / dinle
run_daily.py  günlük otomatik akış
```

## Bilinen sınırlar

- **Reddit:** reddit.com giriş yapmamış istekleri engelliyor ve yeni API uygulaması onaya bağlı;
  bu yüzden üçüncü taraf [Arctic Shift](https://arctic-shift.photon-reddit.com) arşivi kullanılıyor.
  Puan/yorum sayıları arşivlendiği andaki değerdir.
- **nomic-embed-text Türkçe anlamıyor:** acı noktaları İngilizce tutulur.
- **Hacker News verimi düşük:** sadece Ask HN ve 10+ yorumlu postlar analiz edilir.
- **Tekrar engeli yok (henüz):** her gün üretim yapılırsa benzer fikirler gelebilir.
