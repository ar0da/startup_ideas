"""Subreddit karnesi: hangi kaynak işe yarıyor, hangisi gece süresini boşa harcıyor?

Akış:  posts + pain_points + kümeler (cluster.py) + ideas/feedback  ->  kaynak başına tablo  ->  ekran + karne.csv

Ölçütler (kaynak başına):
  post/gün  : günde kaç metin postu geldi (veri akıyor mu?)
  dert%     : postların kaçında gerçek bir problem bulundu (extract.py)
  tool      : kaç tane "araç eksik" türü dert var (fikir üretimine sadece bunlar giriyor)
  küme      : tool dertlerinden kaçı en az 2 kişilik bir kümede (başkası da aynı derdi yaşıyor)
  fikir     : kaç fikirde kanıt olarak kullanıldı, ortalama puanın (Telegram 1-5)

Çalıştırma:  python karne.py
"""
import csv
import json
import time
from collections import defaultdict

import db
from pipeline.cluster import build_clusters
from collectors.reddit import TRACKS

# 3 günlük testin başlangıcı: 99 subreddit'e geçtiğimiz an (2026-12-03 04:00 civarı)
SINCE = int(time.mktime(time.strptime("2026-12-03 04:00", "%Y-%m-%d %H:%M")))


def main():
    stats = defaultdict(lambda: defaultdict(float))   # kaynak -> ölçüt -> değer

    with db.connect() as conn:
        # 1) Post ve dert sayıları (SQL'de GROUP BY ile kaynak başına say)
        rows = conn.execute("""
            SELECT p.source,
                   COUNT(*)                                        AS posts,
                   SUM(pp.has_problem = 1)                         AS problems,
                   SUM(pp.has_problem = 1 AND pp.pain_type='tool') AS tools
            FROM posts p LEFT JOIN pain_points pp ON pp.post_id = p.id
            WHERE p.collected_at >= ? AND p.source LIKE 'reddit/%'
            GROUP BY p.source
        """, (SINCE,)).fetchall()
        days = (time.time() - SINCE) / 86400
        for r in rows:
            s = stats[r["source"]]
            s["posts"], s["problems"], s["tools"] = r["posts"], r["problems"] or 0, r["tools"] or 0
            s["per_day"] = r["posts"] / days

        # 3) Fikir katkısı: fikrin kanıt postları hangi kaynaklardan? + verdiğin puan
        src_of = dict(conn.execute("SELECT id, source FROM posts").fetchall())
        ideas = conn.execute("""
            SELECT i.pain_ids, f.rating FROM ideas i LEFT JOIN feedback f ON f.idea_id = i.id
        """).fetchall()
    for ids_json, rating in ideas:
        for src in {src_of.get(pid) for pid in json.loads(ids_json or "[]")} - {None}:
            stats[src]["ideas"] += 1
            if rating:
                stats[src]["rating_sum"] += rating
                stats[src]["rated"] += 1

    # 2) Kümeye katkı: fikir üretimiyle AYNI ayarla kümele (tool türü, eşik 0.80)
    for c in build_clusters(types=("tool",)):
        if len(c["members"]) >= 2:
            for m in c["members"]:
                stats[m["source"]]["clustered"] += 1
                if len(c["sources"]) >= 2:          # farklı topluluklar aynı derdi yaşıyor = daha güçlü
                    stats[m["source"]]["cross"] += 1

    # Tablo: hangi hatta (b2b/app/crypto) olduğu + karar önerisi
    track_of = {sub: t for t, subs in TRACKS.items() for sub in subs}
    table = []
    for sub in sorted(track_of):
        s = stats["reddit/" + sub]
        posts = s["posts"]
        row = {
            "sub": sub, "hat": track_of[sub],
            "post_gun": round(s["per_day"], 1),
            "dert_yuzde": round(100 * s["problems"] / posts) if posts else 0,
            "tool": int(s["tools"]),
            "tool_yuzde": round(100 * s["tools"] / posts) if posts else 0,
            "kume": int(s["clustered"]), "capraz_kume": int(s["cross"]),
            "fikir": int(s["ideas"]),
            "puan": round(s["rating_sum"] / s["rated"], 1) if s["rated"] else "",
        }
        # Basit kural: kümeye hiç katkı yok VE tool oranı düşük -> at. Fikre girip sevdiğin puan aldıysa koru.
        if posts == 0:
            row["karar"] = "AT (veri yok)"
        elif row["puan"] != "" and row["puan"] >= 3:
            row["karar"] = "TUT (fikri beğenildi)"
        elif row["kume"] == 0 and row["tool_yuzde"] < 15:
            row["karar"] = "AT"
        elif row["kume"] <= 1 and row["tool_yuzde"] < 25:
            row["karar"] = "sınırda"
        else:
            row["karar"] = "TUT"
        table.append(row)

    table.sort(key=lambda r: (r["kume"], r["tool"]), reverse=True)
    print(f"\n{days:.1f} günlük veri\n")
    print(f"{'subreddit':<22}{'hat':<7}{'post/g':>7}{'dert%':>7}{'tool':>6}{'tool%':>7}"
          f"{'küme':>6}{'çapraz':>8}{'fikir':>7}{'puan':>6}  karar")
    for r in table:
        print(f"{r['sub']:<22}{r['hat']:<7}{r['post_gun']:>7}{r['dert_yuzde']:>7}{r['tool']:>6}"
              f"{r['tool_yuzde']:>7}{r['kume']:>6}{r['capraz_kume']:>8}{r['fikir']:>7}"
              f"{str(r['puan']):>6}  {r['karar']}")

    with open("karne.csv", "w", newline="", encoding="utf-8-sig") as f:   # utf-8-sig: Excel Türkçe'yi bozmasın
        w = csv.DictWriter(f, fieldnames=table[0].keys())
        w.writeheader()
        w.writerows(table)
    print("\n-> karne.csv yazıldı")


if __name__ == "__main__":
    main()
