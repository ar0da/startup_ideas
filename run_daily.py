"""Günlük otomatik akış: topla -> acı noktası çıkar -> embedding hesapla. (Hepsi yerel, bedava.)

Fikir üretimi (generate) burada YOK: maliyet sorun değil (~$0.012), ama tekrar engeli (Aşama 6)
olmadan her gün aynı kümelerden benzer fikirler gelir -> şimdilik haftada bir elle çalıştırılır.

Windows Görev Zamanlayıcı her gece çalıştırır. Ekranı izleyen olmadığı için
her şey logs/daily.log dosyasına da yazılır.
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
            s.write(text)
            s.flush()   # hemen diske yaz: program çökerse son satırlar kaybolmasın

    def flush(self):
        for s in self.streams:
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


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    log_file = open(LOG_PATH, "a", encoding="utf-8")   # "a" = append: eski logları silme
    sys.stdout = sys.stderr = Tee(sys.__stdout__, log_file)

    print(f"\n{'=' * 60}\nGünlük çalışma: {datetime.datetime.now():%Y-%m-%d %H:%M}")
    results = [
        step("Toplama", collect),
        step("Acı noktası çıkarma", extract_all),
        step("Tür sınıflandırma", classify_all),
        step("Embedding", embed_all),
    ]
    ok = all(results)
    print(f"\nBitti: {'HEPSİ BAŞARILI' if ok else 'BAZI ADIMLAR HATALI'}")
    log_file.close()
    sys.exit(0 if ok else 1)   # çıkış kodu: Görev Zamanlayıcı "son çalışma sonucu"nda gösterir
