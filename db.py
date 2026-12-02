"""Aşama 2: SQLite veritabanı - postları kalıcı olarak sakla.

Akış:  toplayıcı (liste of dict) -> save_posts() -> SQL INSERT -> data.db dosyası
"""
import json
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
        # Aşama 3: her post için LLM analizi. Problem yoksa da satır yazılır (has_problem=0),
        # böylece aynı post bir daha analiz edilmez.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pain_points (
                post_id     TEXT PRIMARY KEY REFERENCES posts(id),  -- hangi posttan çıktı
                has_problem INTEGER,
                problem     TEXT,
                who_has_it  TEXT,
                intensity   INTEGER,            -- 1-5
                analyzed_at INTEGER
            )
        """)
        # Kümeleme: her acı noktasının embedding'i (önbellek: bir kez hesapla, hep kullan)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pain_embeddings (
                post_id TEXT PRIMARY KEY REFERENCES pain_points(post_id),
                vector  TEXT        -- JSON liste: 768 sayı
            )
        """)
        # Aşama 4: üretilen fikirler. 30'u da saklanır, en iyi 10'u selected=1 olur.
        # Kaybedenleri de saklıyoruz: ileride "neden elendi" analizi ve tekrar engeli için.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ideas (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,  -- SQLite numarayı kendisi verir
                run_date      TEXT,       -- '2026-12-02': hangi günün üretimi
                name          TEXT,
                business_type TEXT,       -- SaaS, hizmet, pazar yeri, veri ürünü... (hep "araç" olmasın)
                audience      TEXT,       -- DAR niş
                problem       TEXT,
                solution      TEXT,
                competitor    TEXT,       -- en güçlü mevcut rakip (isimle)
                edge          TEXT,       -- rakip bu nişte neden yetersiz / bizi ne ayırıyor
                mvp           TEXT,       -- ilk hafta ne yapılır
                first_customers TEXT,     -- ilk 10 müşteri nereden bulunur
                revenue_model TEXT,
                pain_ids      TEXT,       -- kaynak acı noktaları, JSON liste: '["rd_abc","hn_123"]'
                cluster_size  INTEGER,    -- fikrin dayandığı kümede kaç post var (kanıt gücü)
                cluster_sources INTEGER,  -- kaç FARKLI topluluktan
                confidence    TEXT,       -- üreticinin güveni: low / medium / high
                details       TEXT,       -- JSON: varsayımlar+deneyler, neden yapmamalı, kanıt linkleri
                s_problem     INTEGER,    -- eleştirmen alt puanları (1-5)
                s_pay         INTEGER,
                s_edge        INTEGER,
                s_build       INTEGER,
                score         INTEGER,    -- toplam (4-20), Python hesaplar
                critique      TEXT,       -- eleştirmenin gerekçesi
                selected      INTEGER,    -- 1 = günün 10 fikrinden biri
                model         TEXT        -- hangi modelle üretildi (karşılaştırma için)
            )
        """)


def migrate():
    """Var olan tablolara yeni sütun ekle (veriyi SİLMEDEN). Kaç kez çalışsa da güvenli."""
    with connect() as conn:
        # PRAGMA table_info: tablonun sütun listesini verir -> sütun zaten var mı bak
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(ideas)")]
        if "tg_message_id" not in cols:
            conn.execute("ALTER TABLE ideas ADD COLUMN tg_message_id INTEGER")
            print("Migration: ideas.tg_message_id eklendi")
        pp_cols = [r["name"] for r in conn.execute("PRAGMA table_info(pain_points)")]
        if "pain_type" not in pp_cols:
            # Şikayet türü: tool (ürün fırsatı) / skill (öğrenince çözülür) / bug (geçici) / other
            conn.execute("ALTER TABLE pain_points ADD COLUMN pain_type TEXT")
            print("Migration: pain_points.pain_type eklendi")
        if "s_fit" not in cols:
            # Aşama 6: kurucu profiline uygunluk (1-5). Profil yoksa NULL kalır.
            conn.execute("ALTER TABLE ideas ADD COLUMN s_fit INTEGER")
            print("Migration: ideas.s_fit eklendi")

        # Aşama 5: Telegram'dan gelen puan ve yorumlar (fikir başına tek satır; yeni puan eskisini ezer)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS feedback (
                idea_id    INTEGER PRIMARY KEY REFERENCES ideas(id),
                rating     INTEGER,     -- 1-5 (butonla)
                comment    TEXT,        -- mesaja reply olarak yazılan yorum
                updated_at INTEGER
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


def unanalyzed_posts(limit=None, source=None):
    # LEFT JOIN: posts'un hepsini al, pain_points'te eşi olmayanlar (IS NULL) = henüz analiz edilmemiş
    # source verilirse (ör. "reddit") sadece o kaynağın postları: LIKE 'reddit%' -> reddit/SaaS, reddit/sysadmin...
    sql = """
        SELECT p.* FROM posts p
        LEFT JOIN pain_points pp ON pp.post_id = p.id
        WHERE pp.post_id IS NULL AND p.source LIKE ?
          -- HN filtresi (ölçüldü): Ask HN / 10+ yorum %10 verim, diğer HN postları %1.7.
          -- Düşük verimlileri hiç analiz etme -> günlük süre ~yarıya iner.
          AND (p.source != 'hn' OR p.is_ask = 1 OR p.num_comments >= 10)
        ORDER BY p.is_ask DESC, p.num_comments DESC
    """
    if limit:
        sql += f" LIMIT {int(limit)}"
    with connect() as conn:
        return conn.execute(sql, ((source or "") + "%",)).fetchall()


def save_pain_point(post_id, result):
    with connect() as conn:
        conn.execute("""
            INSERT OR REPLACE INTO pain_points
                (post_id, has_problem, problem, who_has_it, intensity, analyzed_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (post_id, int(result["has_problem"]), result["problem"],
              result["who_has_it"], result["intensity"], int(time.time())))


def top_pain_points(limit=10):
    # Problemi olanları şiddete göre sırala; post başlığını da JOIN ile yanına getir
    with connect() as conn:
        return conn.execute("""
            SELECT pp.*, p.title FROM pain_points pp
            JOIN posts p ON p.id = pp.post_id
            WHERE pp.has_problem = 1
            ORDER BY pp.intensity DESC, p.num_comments DESC
            LIMIT ?
        """, (limit,)).fetchall()


def recent_pain_points(limit=40):
    # Fikir üretiminin girdisi: en son analiz edilen, problemi olan acı noktaları
    with connect() as conn:
        return conn.execute("""
            SELECT pp.post_id, pp.problem, pp.who_has_it, pp.intensity, p.source
            FROM pain_points pp JOIN posts p ON p.id = pp.post_id
            WHERE pp.has_problem = 1
            ORDER BY pp.analyzed_at DESC
            LIMIT ?
        """, (limit,)).fetchall()


def save_ideas(ideas, run_date, model):
    with connect() as conn:
        for i in ideas:
            conn.execute("""
                INSERT INTO ideas (run_date, name, business_type, audience, problem, solution,
                                   competitor, edge, mvp, first_customers, revenue_model, pain_ids,
                                   cluster_size, cluster_sources, confidence, details,
                                   s_problem, s_pay, s_edge, s_build, s_fit, score, critique,
                                   selected, model)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (run_date, i.get("name"), i.get("business_type"), i.get("audience"),
                  i.get("problem"), i.get("solution"), i.get("competitor"), i.get("edge"),
                  i.get("mvp"), i.get("first_customers"), i.get("revenue_model"),
                  json.dumps(i.get("pain_ids", [])),   # liste -> JSON metni
                  i.get("cluster_size"), i.get("cluster_sources"), i.get("confidence"),
                  json.dumps({k: i.get(k) for k in ("assumptions", "why_not", "evidence_urls")},
                             ensure_ascii=False),   # Türkçe karakterler ş diye kaçmasın
                  i.get("s_problem"), i.get("s_pay"), i.get("s_edge"), i.get("s_build"),
                  i.get("s_fit"), i.get("score"), i.get("critique"), int(i.get("selected", False)), model))


if __name__ == "__main__":
    from collectors import hn, reddit

    init_db()
    before = count_posts()
    # Her toplayıcı aynı formatta liste döndürüyor -> save_posts ikisini de aynı şekilde kaydeder
    save_posts(hn.fetch_posts())
    save_posts(reddit.fetch_posts())
    after = count_posts()
    print(f"Önce: {before} kayıt -> Sonra: {after} kayıt (+{after - before} yeni)\n")

    print("Öncelikli postlar:")
    for row in top_posts(5):
        etiket = "[ASK] " if row["is_ask"] else ""
        print(f"{row['num_comments']:>4} yorum | {etiket}{row['title']}")
