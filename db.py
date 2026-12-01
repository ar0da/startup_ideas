"""Aşama 2: SQLite veritabanı - postları kalıcı olarak sakla.

Akış:  toplayıcı (liste of dict) -> save_posts() -> SQL INSERT -> data.db dosyası
"""
import sqlite3
import time

DB_PATH = "data.db"   # tek dosya; .gitignore'da (*.db) olduğu için git'e girmez


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row   # satırlara row["title"] diye isimle erişebilelim
    return conn


def init_db():
    # IF NOT EXISTS: tablo varsa dokunma -> her çalıştırmada güvenle çağrılabilir
    with connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS posts (
                id           TEXT PRIMARY KEY,   -- aynı id ikinci kez girilemez
                source       TEXT NOT NULL,
                title        TEXT,
                text         TEXT,
                url          TEXT,
                score        INTEGER,
                num_comments INTEGER,
                is_ask       INTEGER,            -- SQLite'ta boolean yok: 0 / 1
                created_at   INTEGER,            -- Unix zamanı
                collected_at INTEGER             -- biz ne zaman çektik
            )
        """)


def save_posts(posts):
    now = int(time.time())
    with connect() as conn:   # "with": blok bitince otomatik commit eder
        for p in posts:
            # Upsert: id yoksa ekle; varsa (ON CONFLICT) sadece güncel rakamları yaz
            # ? işaretleri: değerleri SQL metnine elle yapıştırmıyoruz -> SQL injection'a karşı güvenli
            conn.execute("""
                INSERT INTO posts (id, source, title, text, url, score,
                                   num_comments, is_ask, created_at, collected_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    score = excluded.score,
                    num_comments = excluded.num_comments
            """, (p["id"], p["source"], p["title"], p["text"], p["url"], p["score"],
                  p["num_comments"], int(p["is_ask"]), p["created_at"], now))


def count_posts():
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]


def top_posts(limit=10):
    # Öncelik: önce Ask HN'ler, sonra en çok yorum alanlar (tartışma = acı noktası ihtimali)
    with connect() as conn:
        return conn.execute("""
            SELECT * FROM posts
            ORDER BY is_ask DESC, num_comments DESC
            LIMIT ?
        """, (limit,)).fetchall()


if __name__ == "__main__":
    from collectors.hn import fetch_posts

    init_db()
    before = count_posts()
    save_posts(fetch_posts())
    after = count_posts()
    print(f"Önce: {before} kayıt -> Sonra: {after} kayıt (+{after - before} yeni)\n")

    print("Öncelikli postlar:")
    for row in top_posts(5):
        etiket = "[ASK] " if row["is_ask"] else ""
        print(f"{row['num_comments']:>4} yorum | {etiket}{row['title']}")
