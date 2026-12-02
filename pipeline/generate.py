"""Aşama 4: Acı noktalarından fikir üret -> eleştir -> en iyi 10'u seç.

Akış:  db (40 acı noktası) -> [ÜRETİCİ: 30 fikir] -> [ELEŞTİRMEN: 1-10 puan]
       -> Python sıralar -> en iyi 10 selected=1 -> ideas tablosu

Çalıştırma (proje klasöründen):  python -m pipeline.generate
"""
import datetime
import json
import os

from dotenv import load_dotenv
from openai import OpenAI, OpenAIError

import db

load_dotenv()
client = OpenAI(api_key=os.getenv("EXCHANGE_API_KEY"), base_url=os.getenv("EXCHANGE_BASE_URL"))

# Ana model + (varsa) yedek. Fallback .env'de yoksa liste tek elemanlı kalır.
MODELS = [m for m in [os.getenv("EXCHANGE_MODEL"), os.getenv("EXCHANGE_FALLBACK_MODEL")] if m]
MAX_RETRIES = 3
N_IDEAS, N_SELECT = 30, 10

# Kullanıcı geri bildirimi (v1): "fikirler yüzeysel, hep bir araç, uygulanabilirlik düşük,
# rekabet yüksek" -> dar niş, rakip + fark, iş türü çeşitliliği, somut ilk adımlar zorunlu.
GENERATOR = f"""You are a startup idea generator. You receive real pain points collected from
Hacker News and Reddit. Generate {N_IDEAS} DIFFERENT startup ideas based on them.

Rules:
- Every idea must solve one or more of the given pain points. Reference them in pain_ids.
- SKIP pain points that are temporary bugs (e.g. "after the latest update X broke") - the vendor
  will fix them in weeks. Prefer recurring, structural problems.
- NARROW NICHE: target a specific, reachable group, not a broad market.
  Bad: "e-commerce sellers". Good: "handmade jewelry sellers on Etsy + Shopify doing 50-500 orders/month".
- VARY the business type. Use a mix of: productized service, done-for-you service, marketplace,
  data/report product, template/kit, community, browser extension, niche SaaS, API.
  At most 1/3 of ideas may be SaaS tools.
- FORBIDDEN generic patterns: "AI-powered platform", "dashboard that monitors X",
  "all-in-one tool". If you can't say what makes it different, don't include the idea.
- competitor: name the strongest EXISTING product/company solving this today.
- edge: why that competitor fails THIS niche and what we do differently (concrete).
- mvp: what a solo developer builds/does in the FIRST WEEK (no-code or manual is fine).
- first_customers: exactly where to find the first 10 paying customers (specific subreddit,
  community, directory, outreach method).
- Write all text fields in TURKISH, 1-2 sentences each. Keep product/company names as they are.

Return JSON exactly in this shape:
{{"ideas": [{{"name": "...", "business_type": "...", "audience": "...", "problem": "...",
"solution": "...", "competitor": "...", "edge": "...", "mvp": "...", "first_customers": "...",
"revenue_model": "...", "pain_ids": ["..."]}}]}}"""

CRITIC = """You are a harsh, experienced early-stage investor. Score each startup idea on
4 criteria, each 1-5 (use the FULL range, 1 and 5 are allowed):
- problem: Is the pain real, frequent and lasting? (1 = one-off bug or imagined, 5 = daily pain)
- pay: Will this niche PAY for it? (1 = nobody pays, 5 = clear budget exists)
- edge: Is it truly different from the named competitor? (1 = generic copy / "AI tool for X",
  5 = competitor clearly can't serve this niche)
- build: Can ONE developer launch it in 1-2 months and reach the first customers as described?
  (1 = needs big team/regulation/huge data, 5 = doable now)
Penalize ideas based on advertisement posts or vague descriptions.
critique: one sentence in TURKISH naming the BIGGEST weakness.

Return JSON exactly in this shape:
{"scores": [{"index": 0, "problem": 3, "pay": 2, "edge": 4, "build": 5, "critique": "..."}]}"""


def call_json(system, user, required_key):
    """LLM'e sor, JSON cevabı çöz. Hata olursa tekrar dene, model çökerse yedeğe geç."""
    for model in MODELS:
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                resp = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "system", "content": system},
                              {"role": "user", "content": user}],
                    response_format={"type": "json_object"},   # "geçerli JSON üret" (şema değil!)
                    temperature=0.9 if required_key == "ideas" else 0.2,  # üretirken yaratıcı, eleştirirken tutarlı
                )
                data = json.loads(resp.choices[0].message.content)
                if required_key not in data:   # JSON geçerli ama beklediğimiz yapıda değil
                    raise ValueError(f"'{required_key}' alanı yok")
                u = resp.usage
                print(f"   [{model}] token: {u.prompt_tokens} girdi + {u.completion_tokens} çıktı")
                return data[required_key], model
            except (json.JSONDecodeError, ValueError) as e:
                print(f"   ! [{model}] deneme {attempt}/{MAX_RETRIES}: bozuk cevap: {e}")
            except OpenAIError as e:
                # API hatası (sağlayıcı çöktü, limit doldu...) -> bu modeli bırak, yedeğe geç
                print(f"   ! [{model}] API hatası, sıradaki modele geçiliyor: {e}")
                break
    raise RuntimeError("Hiçbir model geçerli cevap veremedi.")


def main():
    db.init_db()
    pains = db.recent_pain_points(40)
    print(f"{len(pains)} acı noktası girdi olarak kullanılacak.\n")

    # 1) ÜRET: acı noktalarını id'leriyle birlikte metin listesine çevir
    pain_text = "\n".join(
        f"[{p['post_id']}] ({p['source']}) {p['who_has_it']}: {p['problem']}" for p in pains)
    print("1) Fikirler üretiliyor...")
    ideas, model = call_json(GENERATOR, pain_text, "ideas")
    print(f"   {len(ideas)} fikir geldi.\n")

    # 2) ELEŞTİR: fikirleri numaralandırıp ayrı bir çağrıyla puanlat
    # Eleştirmen rakibi, farkı, MVP'yi ve ilk müşteri planını da görsün -> bunları da puanlayabilsin
    ideas_text = "\n".join(
        f"[{i}] {x.get('name')} ({x.get('business_type')}) | Kitle: {x.get('audience')} | "
        f"Problem: {x.get('problem')} | Çözüm: {x.get('solution')} | "
        f"Rakip: {x.get('competitor')} | Fark: {x.get('edge')} | MVP: {x.get('mvp')} | "
        f"İlk müşteri: {x.get('first_customers')} | Gelir: {x.get('revenue_model')}"
        for i, x in enumerate(ideas))
    print("2) Eleştirmen puanlıyor...")
    scores, _ = call_json(CRITIC, ideas_text, "scores")

    # Alt puanları index üzerinden fikirlere bağla; toplamı Python hesaplar (4-20)
    for s in scores:
        i = int(s.get("index", -1))
        if 0 <= i < len(ideas):
            x = ideas[i]
            # int(): model bazen sayıyı "4" diye metin olarak yazar
            x["s_problem"], x["s_pay"] = int(s.get("problem", 0)), int(s.get("pay", 0))
            x["s_edge"], x["s_build"] = int(s.get("edge", 0)), int(s.get("build", 0))
            x["score"] = x["s_problem"] + x["s_pay"] + x["s_edge"] + x["s_build"]
            x["critique"] = s.get("critique")

    # 3) SEÇ: sıralama işini Python yapar (bedava, her seferinde aynı sonuç)
    ranked = sorted(ideas, key=lambda x: x.get("score", 0), reverse=True)
    for x in ranked[:N_SELECT]:
        x["selected"] = True

    today = datetime.date.today().isoformat()
    db.save_ideas(ideas, today, model)

    print(f"\nGünün en iyi {N_SELECT} fikri:\n")
    for x in ranked[:N_SELECT]:
        print(f"({x.get('score')}/20  P{x.get('s_problem')} Ö{x.get('s_pay')} "
              f"F{x.get('s_edge')} Y{x.get('s_build')})  {x.get('name')}  [{x.get('business_type')}]")
        print(f"   Kitle   : {x.get('audience')}")
        print(f"   Çözüm   : {x.get('solution')}")
        print(f"   Rakip   : {x.get('competitor')} -> Fark: {x.get('edge')}")
        print(f"   MVP     : {x.get('mvp')}")
        print(f"   İlk 10  : {x.get('first_customers')}")
        print(f"   Eleştiri: {x.get('critique')}\n")

    # İş türü dağılımı: "hep araç" sorunu çözüldü mü?
    types = {}
    for x in ideas:
        types[x.get("business_type")] = types.get(x.get("business_type"), 0) + 1
    print(f"İş türü dağılımı ({len(ideas)} fikir):", types)


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")   # emoji / özel karakterde print çökmesin
    main()
