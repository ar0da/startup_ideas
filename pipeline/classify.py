"""Aşama 6: Acı noktalarını TÜRE göre sınıflandır (lokal Ollama, bedava).

Neden: r/SaaS'taki şikayetlerin çoğu "ürün eksik" değil "kurucu bir şeyi bilmiyor" türünde
("22 kullanıcı var ama ödeyen yok"). Bunlardan çıkan fikirler (danışmanlık, şablon) müşterinin
kendi öğrenip yapabileceği şeyler -> para etmez. Fikir üretimine sadece "tool" türü girer.

Akış:  pain_points (pain_type boş) -> Ollama (önce gerekçe, sonra tür) -> pain_type sütunu

Çalıştırma:  python -m pipeline.classify
"""
import json
import sys

import requests

import db

URL = "http://localhost:11434/api/chat"
MODEL = "qwen3.5:4b"
TYPES = ["tool", "skill", "bug", "other"]

# Aşama 3 dersi: önce gerekçe (reason), SONRA karar (type) -> model düşünmeden karar vermesin
SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {"type": "string"},
        "type": {"type": "string", "enum": TYPES},   # enum: sadece bu 4 değerden biri olabilir
    },
    "required": ["reason", "type"],
}

SYSTEM = """Classify a complaint by WHAT would solve it.

- tool: a product/tool/service is missing, broken, too expensive or too manual. People would
  need to BUY or USE something new. A person could NOT fix it just by learning.
- skill: the person lacks knowledge, skill, strategy, motivation or advice (marketing, sales,
  pricing, validation, hiring know-how). Solvable by learning, a guide or a template.
- bug: a temporary bug, outage or broken update of a specific vendor; the vendor will fix it.
- other: personal situation, opinion, legal/regulatory change, or unclear.

Examples:
"Founders manually handle Stripe disputes, which is tedious and prone to missing deadlines." -> tool
"SaaS companies face payment gateway fees and frozen payments due to country restrictions." -> tool
"The startup has zero paying customers despite having 22 users and a live product." -> skill
"Solo founders spend too much time building products and not enough time marketing them." -> skill
"Windows 11 clients cannot change their AD passwords after the November cumulative update." -> bug

reason: one short sentence. Then type."""


def classify(title, problem):
    payload = {
        "model": MODEL, "stream": False, "think": False,
        "format": SCHEMA, "options": {"temperature": 0},
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": f"Post title: {title}\nComplaint: {problem}"}],
    }
    for attempt in range(3):
        try:
            r = requests.post(URL, json=payload, timeout=120)
            r.raise_for_status()
            result = json.loads(r.json()["message"]["content"])
            if result["type"] in TYPES:
                return result
        except (json.JSONDecodeError, KeyError, requests.RequestException) as e:
            print(f"   ! deneme {attempt + 1}/3: {e}")
    return None


def main():
    db.init_db()
    db.migrate()
    with db.connect() as conn:
        rows = conn.execute("""
            SELECT pp.post_id, pp.problem, p.title, p.source FROM pain_points pp
            JOIN posts p ON p.id = pp.post_id
            WHERE pp.has_problem = 1 AND pp.pain_type IS NULL
        """).fetchall()
    print(f"{len(rows)} acı noktası sınıflandırılacak.\n")

    for i, row in enumerate(rows, 1):
        result = classify(row["title"], row["problem"])
        if result is None:
            continue   # boş kalır -> bir sonraki çalıştırmada tekrar denenir
        with db.connect() as conn:
            conn.execute("UPDATE pain_points SET pain_type = ? WHERE post_id = ?",
                         (result["type"], row["post_id"]))
        print(f"[{i}/{len(rows)}] {result['type']:<5} | {row['problem'][:90]}")

    # Özet: kaynak x tür tablosu -> gürültü nerede?
    with db.connect() as conn:
        stats = conn.execute("""
            SELECT p.source, pp.pain_type, COUNT(*) n FROM pain_points pp
            JOIN posts p ON p.id = pp.post_id
            WHERE pp.has_problem = 1 AND pp.pain_type IS NOT NULL
            GROUP BY p.source, pp.pain_type
        """).fetchall()
    table = {}
    for s in stats:
        table.setdefault(s["source"], {})[s["pain_type"]] = s["n"]
    print(f"\n{'kaynak':<22}" + "".join(f"{t:>7}" for t in TYPES) + "   tool %")
    for src, counts in sorted(table.items(), key=lambda kv: -sum(kv[1].values())):
        total = sum(counts.values())
        print(f"{src:<22}" + "".join(f"{counts.get(t, 0):>7}" for t in TYPES)
              + f"   {100 * counts.get('tool', 0) / total:.0f}%")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
