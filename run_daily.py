"""Otomatik akış (Windows Görev Zamanlayıcı çalıştırır, kurulum: setup_tasks.ps1).

  python run_daily.py        -> her gece: topla -> extract -> sınıflandır -> embedding (yerel, bedava)
  python run_daily.py ideas  -> 3 günde bir: fikir üret + Telegram'a gönder (~1 cent)

Fikirler 3 günde bir: her gün üretilirse aynı kümelerden benzer fikirler gelir (tekrar engeli yok).
Ekranı izleyen olmadığı için her şey logs/daily.log dosyasına da yazılır.
"""
import datetime
import os
import sys
import time
import traceback

# 1) Çalışma klasörünü sabitle: Görev Zamanlayıcı bizi C:\Windows\System32 gibi bir yerden
#    başlatabilir; o zaman "data.db" yanlış yerde, boş bir veritabanı olarak oluşur.
os.chdir(os.path.dirname(os.path.abspath(__file__)))

os.makedirs("logs", exist_ok=True)
LOG_PATH = os.path.join("logs", "daily.log")


class Tee:
    """print() çıktısını hem ekrana hem log dosyasına yazar (Unix'teki 'tee' komutu gibi)."""
    def __init__(self, *streams):
        self.streams = streams

    def write(self, text):
        for s in self.streams:
            if s is None:
                continue   # pythonw.exe (penceresiz) ile çalışınca ekran yok: sadece dosyaya yaz
            s.write(text)
            s.flush()   # hemen diske yaz: program çökerse son satırlar kaybolmasın

    def flush(self):
        for s in self.streams:
            if s is not None:
                s.flush()


def step(name, func):
    """Bir adımı çalıştır; hata olursa logla ama akışı DURDURMA. Başarılı mı döndür."""
    print(f"\n----- {name} -----")
    start = time.time()
    try:
        func()
        print(f"[OK] {name} ({time.time() - start:.0f} sn)")
        return True
    except Exception:
        print(f"[HATA] {name}:\n{traceback.format_exc()}")
        return False


def collect():
    import db
    from collectors import hn, reddit
    db.init_db()
    before = db.count_posts()
    db.save_posts(hn.fetch_posts())
    db.save_posts(reddit.fetch_posts())
    print(f"Post sayısı: {before} -> {db.count_posts()}")


def extract_all():
    from pipeline import extract
    extract.main()   # limit yok: analiz edilmemiş tüm postlar


def classify_all():
    from pipeline import classify
    classify.main()   # yeni acı noktalarının türü: tool / skill / bug / other


def embed_all():
    from pipeline import cluster
    cluster.load_points()   # embedding'i eksik olanları hesaplar ve önbelleğe yazar


def generate_ideas():
    from pipeline import generate
    generate.main()


def send_ideas():
    import bot
    bot.send()


if __name__ == "__main__":
    # python run_daily.py        -> günlük veri akışı (her gece)
    # python run_daily.py ideas  -> fikir üret + Telegram'a gönder (3 günde bir, ~1 cent)
    if sys.__stdout__ is not None:
        sys.stdout.reconfigure(encoding="utf-8")
    log_file = open(LOG_PATH, "a", encoding="utf-8")   # "a" = append: eski logları silme
    sys.stdout = sys.stderr = Tee(sys.__stdout__, log_file)

    # Uyku engeli: bu laptop "Modern Standby" kullanıyor. Uyandırma zamanlayıcısı makineyi uyandırıyor
    # ama Windows ~1 dk sonra tekrar uyutuyor -> 2026-12-03'te toplama ortasında donup 4 saat sonra
    # süre sınırından öldürüldü. SetThreadExecutionState: "ben çalışırken sistemi uyutma" (ekran kapanabilir).
    if os.name == "nt":
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)

    mode = sys.argv[1] if len(sys.argv) > 1 else "daily"
    print(f"\n{'=' * 60}\n{mode} çalışma: {datetime.datetime.now():%Y-%m-%d %H:%M}")
    if mode == "ideas":
        results = [
            step("Fikir üretimi", generate_ideas),
            step("Telegram'a gönderme", send_ideas),
        ]
    else:
        results = [
            step("Toplama", collect),
            step("Acı noktası çıkarma", extract_all),
            step("Tür sınıflandırma", classify_all),
            step("Embedding", embed_all),
        ]
    ok = all(results)
    print(f"\nBitti: {'HEPSİ BAŞARILI' if ok else 'BAZI ADIMLAR HATALI'}")
    # Önce stdout'u geri al, SONRA dosyayı kapat. Yoksa Python kapanırken kapalı dosyaya flush
    # etmeye çalışıp çıkış kodunu 120 yapıyor (iş başarılı olsa bile Zamanlayıcı "hata" görür).
    sys.stdout = sys.stderr = sys.__stdout__
    log_file.close()
    sys.exit(0 if ok else 1)   # çıkış kodu: Görev Zamanlayıcı "son çalışma sonucu"nda gösterir
