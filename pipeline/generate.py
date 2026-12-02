"""Aşama 4 (v3): Kümelerden DERİN fikir üret -> güçlü modelle eleştir -> sırala.

Akış:  cluster.py (en güçlü 5 küme) -> her küme için ham post alıntıları
       -> [ÜRETİCİ, ucuz model: küme başına 0-2 fikir + varsayım/deney/neden-yapma]
       -> [ELEŞTİRMEN, güçlü model: 4 kriter x 1-5] -> Python toplar, sıralar -> ideas tablosu

v1: 40 tek cümlelik acı noktası -> 30 fikir  => yüzeysel, hep "araç"
v2: + dar niş, rakip, MVP                   => daha detaylı ama kalite aynı
v3: tekrar eden problem KÜMELERİ + ham metin => kanıta dayalı, az ama derin

Çalıştırma (proje klasöründen):  python -m pipeline.generate
"""
import datetime
import json
import os

from dotenv import load_dotenv
from openai import OpenAI, OpenAIError

import db
from collectors import reddit
from pipeline.cluster import build_clusters, cosine
from pipeline.extract import clean

load_dotenv()
client = OpenAI(api_key=os.getenv("EXCHANGE_API_KEY"), base_url=os.getenv("EXCHANGE_BASE_URL"))

# İki kademe: ucuz model üretir, güçlü model eleştirir. Eleştirmen ayarlı değilse üreticiyi kullan.
GEN_MODELS = [m for m in [os.getenv("EXCHANGE_MODEL"), os.getenv("EXCHANGE_FALLBACK_MODEL")] if m]
CRITIC_MODELS = [m for m in [os.getenv("EXCHANGE_CRITIC_MODEL"), os.getenv("EXCHANGE_MODEL")] if m]

MAX_RETRIES = 3
N_CLUSTERS = 5        # en güçlü kaç küme
MAX_SEED_SIM = 0.76   # seçilen kümelerin çekirdekleri bundan benzerse "kardeş" sayılır, atlanır
MIN_CLUSTER = 3       # bundan küçük kümeler kanıt sayılmaz
POSTS_PER_CLUSTER = 8  # her kümeden kaç post alıntısı
EXCERPT_CHARS = 500    # her posttan kaç karakter

GENERATOR = """You are a startup analyst. You receive ONE cluster of real complaints collected
from Reddit and Hacker News. Several different people describe related pains in their own words.

Your job: find the COMMON underlying problem and propose 0-2 startup ideas that solve it.

Rules:
- Base everything ONLY on the given evidence. Do not pretend there is demand or willingness to
  pay unless the posts show it. If the evidence is weak or the posts are about temporary bugs,
  return fewer ideas (or an empty list) and set confidence to "low".
- Read the raw posts carefully: workarounds people tried and why they failed are the best clues.
- NARROW NICHE: a specific, reachable group. Not "small businesses".
- No generic patterns ("AI-powered platform", "dashboard for X", "all-in-one tool").
- competitor: strongest EXISTING product solving this today. edge: why it fails this niche.
- mvp: what ONE developer can build/do in 1-2 weeks (manual / no-code is fine).
- first_customers: exactly where to find the first 10 paying customers.
- assumptions: the 3 RISKIEST assumptions, each with a cheap experiment (< 1 week, < $50).
- why_not: the strongest honest reason NOT to build this.
- evidence_post_ids: which post ids support this idea.
- Write text fields in TURKISH (1-2 sentences). Keep product/company names as they are.

Return JSON exactly in this shape:
{"ideas": [{"name": "...", "business_type": "...", "audience": "...", "problem": "...",
"solution": "...", "competitor": "...", "edge": "...", "mvp": "...", "first_customers": "...",
"revenue_model": "...", "assumptions": [{"assumption": "...", "experiment": "..."}],
"why_not": "...", "confidence": "low|medium|high", "evidence_post_ids": ["..."]}]}"""

CRITIC = """You are a harsh, experienced early-stage investor. Score each startup idea on
4 criteria, each 1-5 (use the FULL range, 1 and 5 are allowed):
- problem: Is the pain real, frequent and lasting? Consider how many people reported it.
  (1 = one-off bug or imagined, 5 = many people, daily pain)
- pay: Will this niche PAY for it? (1 = nobody pays, 5 = clear budget exists)
  DIY RULE: if customers could solve it themselves with a template, a guide, a free tool or one
  weekend of learning (e.g. "launch checklist", "pricing advice", "outreach coaching"), pay <= 2.
  They would learn once and never pay again.
- edge: Is it truly different from the named competitor? (1 = generic copy, 5 = competitor
  clearly can't serve this niche)
- build: Can ONE developer launch it in 1-2 months and reach the first customers as described?
Penalize ideas whose evidence is weak or that claim demand the evidence doesn't show.
critique: one sentence in TURKISH naming the BIGGEST weakness."""

PROFILE_PATH = "KURUCU_PROFILI.md"


def load_profile():
    """Kurucu profilini oku (yoksa None). İlk satır (# başlık, isim içerir) API'ye gönderilmez."""
    if not os.path.exists(PROFILE_PATH):
        return None
    with open(PROFILE_PATH, encoding="utf-8") as f:
        lines = f.read().splitlines()
    return "\n".join(l for l in lines if not l.startswith("# ")).strip()


def critic_prompt(profile):
    """Profil varsa 5. kriter (fit) eklenir; yoksa eski 4 kriterli eleştirmen."""
    if not profile:
        return CRITIC + """

Return JSON exactly in this shape:
{"scores": [{"index": 0, "problem": 3, "pay": 2, "edge": 4, "build": 5, "critique": "..."}]}"""
    return CRITIC + f"""
- fit: How well does the idea fit THIS founder (skills, access, interests, constraints below)?
  (1 = needs skills/access/budget the founder clearly lacks, 5 = founder has an unfair advantage)
  Score fit independently: a great idea can have low fit, a weak idea can have high fit.

FOUNDER PROFILE:
{profile}

Return JSON exactly in this shape:
{{"scores": [{{"index": 0, "problem": 3, "pay": 2, "edge": 4, "build": 5, "fit": 3, "critique": "..."}}]}}"""


def call_json(models, system, user, required_key, temperature):
    """LLM'e sor, JSON cevabı çöz. Bozuk cevapta tekrar dene, API hatasında sıradaki modele geç."""
    for model in models:
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                resp = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "system", "content": system},
                              {"role": "user", "content": user}],
                    response_format={"type": "json_object"},
                    temperature=temperature,
                )
                data = json.loads(resp.choices[0].message.content)
                if required_key not in data:
                    raise ValueError(f"'{required_key}' alanı yok")
                u = resp.usage
                # Gizli "düşünme" token'ları: ekranda görünmez ama faturaya çıktı fiyatından yansır
                details = getattr(u, "completion_tokens_details", None)
                reasoning = getattr(details, "reasoning_tokens", None) if details else None
                extra = f" (bunun {reasoning} tanesi gizli düşünme)" if reasoning else ""
                print(f"   [{model}] token: {u.prompt_tokens} girdi + {u.completion_tokens} çıktı{extra}")
                return data[required_key], model
            except (json.JSONDecodeError, ValueError) as e:
                print(f"   ! [{model}] deneme {attempt}/{MAX_RETRIES}: bozuk cevap: {e}")
            except OpenAIError as e:
                print(f"   ! [{model}] API hatası, sıradaki modele geçiliyor: {e}")
                break
    raise RuntimeError("Hiçbir model geçerli cevap veremedi.")


def select_diverse(clusters, n):
    """Büyükten küçüğe gez; çekirdeği seçilmiş bir kümeninkine çok benzeyeni atla.
    Neden: lider kümeleme aynı konuyu birkaç 'kardeş' kümeye bölebiliyor; körü körüne en büyük 5'i
    alınca 5 kümenin 4'ü 'kurucular müşteri bulamıyor' çıktı -> 9 fikrin 7'si aynı tema.
    (Arama motorlarındaki MMR fikri: alakalı AMA birbirine benzemeyen sonuçlar.)"""
    chosen = []
    for c in clusters:
        if len(c["members"]) < MIN_CLUSTER:
            break   # liste büyüklüğe göre sıralı: buradan sonrası hep daha küçük
        sims = [cosine(c["center"], s["center"]) for s in chosen]
        if all(sim < MAX_SEED_SIM for sim in sims):
            chosen.append(c)
        else:
            print(f"   (kardeş küme atlandı, benzerlik {max(sims):.2f}): {c['members'][0]['problem'][:60]}")
        if len(chosen) == n:
            break
    return chosen


def cluster_brief(c):
    """Bir kümeyi modele gidecek metne çevir: özet + her postun ham alıntısı."""
    srcs = sorted(c["sources"])
    lines = [f"CLUSTER: {len(c['members'])} posts from {len(srcs)} communities ({', '.join(srcs)})\n"]
    for m in c["members"][:POSTS_PER_CLUSTER]:
        excerpt = clean(m["text"])[:EXCERPT_CHARS] or "(no text)"
        lines.append(f"--- post_id: {m['post_id']} | {m['source']}\n"
                     f"Title: {m['title']}\nSummary: {m['problem']}\nRaw: {excerpt}\n")
    return "\n".join(lines)


def main():
    db.init_db()
    db.migrate()   # s_fit sütunu yoksa ekle
    profile = load_profile()
    print(f"Kurucu profili: {'VAR -> eleştirmen fit puanı verecek' if profile else 'yok'}")
    # Sadece "tool" türü: skill (öğrenince çözülür) ve bug (geçici) fikir üretimine girmez
    # Sadece b2b hattı (HN + iş subreddit'leri). App hattı veri topluyor ama henüz üretime girmiyor.
    sources = ["hn"] + ["reddit/" + s for s in reddit.TRACKS["b2b"]]
    clusters = select_diverse(build_clusters(types=("tool",), sources=sources), N_CLUSTERS)
    print(f"Birbirinden farklı en güçlü {len(clusters)} küme kullanılacak.\n")

    # 1) ÜRET: her küme için ayrı çağrı -> model tek bir probleme odaklansın
    ideas, gen_model = [], None
    for n, c in enumerate(clusters, 1):
        print(f"1.{n}) Küme ({len(c['members'])} post, {len(c['sources'])} kaynak): "
              f"{c['members'][0]['problem'][:70]}...")
        # Dil talimatını mesajın SONUNA da ekle: uzun prompt'ta baştaki kuralı unutup İngilizce yazıyordu
        brief = cluster_brief(c) + "\n\nREMINDER: write all text fields in TURKISH."
        result, gen_model = call_json(GEN_MODELS, GENERATOR, brief, "ideas", 0.8)
        url_of = {m["post_id"]: m["url"] for m in c["members"]}
        for x in result:
            x["cluster_size"] = len(c["members"])
            x["cluster_sources"] = len(c["sources"])
            x["pain_ids"] = x.get("evidence_post_ids", [])
            x["evidence_urls"] = [url_of[p] for p in x["pain_ids"] if p in url_of]
            ideas.append(x)
        print(f"     -> {len(result)} fikir")

    if not ideas:
        print("Hiç fikir çıkmadı (kanıtlar zayıf).")
        return

    # 2) ELEŞTİR: tüm fikirler tek çağrıda, güçlü modelle (karşılaştırarak puanlasın)
    ideas_text = "\n".join(
        f"[{i}] {x.get('name')} ({x.get('business_type')}) | Kanıt: {x['cluster_size']} post, "
        f"{x['cluster_sources']} topluluk, güven: {x.get('confidence')} | Kitle: {x.get('audience')} | "
        f"Problem: {x.get('problem')} | Çözüm: {x.get('solution')} | Rakip: {x.get('competitor')} | "
        f"Fark: {x.get('edge')} | MVP: {x.get('mvp')} | İlk müşteri: {x.get('first_customers')} | "
        f"Gelir: {x.get('revenue_model')} | Neden yapmamalı: {x.get('why_not')}"
        for i, x in enumerate(ideas))
    print(f"\n2) Eleştirmen {len(ideas)} fikri puanlıyor...")
    scores, critic_model = call_json(CRITIC_MODELS, critic_prompt(profile), ideas_text, "scores", 0.2)

    for s in scores:
        i = int(s.get("index", -1))
        if 0 <= i < len(ideas):
            x = ideas[i]
            x["s_problem"], x["s_pay"] = int(s.get("problem", 0)), int(s.get("pay", 0))
            x["s_edge"], x["s_build"] = int(s.get("edge", 0)), int(s.get("build", 0))
            x["score"] = x["s_problem"] + x["s_pay"] + x["s_edge"] + x["s_build"]
            if profile:
                x["s_fit"] = int(s.get("fit", 0))
                x["score"] += x["s_fit"]   # profil varsa toplam 5-25
            x["critique"] = s.get("critique")

    # 3) SIRALA ve kaydet (artık az fikir var -> hepsi "selected")
    ranked = sorted(ideas, key=lambda x: x.get("score", 0), reverse=True)
    for x in ranked:
        x["selected"] = True
    db.save_ideas(ranked, datetime.date.today().isoformat(), f"{gen_model} + {critic_model}")

    print(f"\n{'=' * 70}\nGünün fikirleri (üretici: {gen_model}, eleştirmen: {critic_model})\n")
    max_score = 25 if profile else 20
    for x in ranked:
        fit = f" Uyum{x.get('s_fit')}" if profile else ""
        print(f"({x.get('score')}/{max_score}  P{x.get('s_problem')} Ö{x.get('s_pay')} F{x.get('s_edge')} "
              f"Y{x.get('s_build')}{fit})  {x.get('name')}  [{x.get('business_type')}]")
        print(f"   Kanıt   : {x['cluster_size']} post, {x['cluster_sources']} topluluk | güven: {x.get('confidence')}")
        print(f"   Kitle   : {x.get('audience')}")
        print(f"   Problem : {x.get('problem')}")
        print(f"   Çözüm   : {x.get('solution')}")
        print(f"   Rakip   : {x.get('competitor')} -> Fark: {x.get('edge')}")
        print(f"   MVP     : {x.get('mvp')}")
        for a in (x.get("assumptions") or [])[:3]:
            print(f"   Varsayım: {a.get('assumption')}  -> Deney: {a.get('experiment')}")
        print(f"   Yapmama sebebi: {x.get('why_not')}")
        print(f"   Eleştiri: {x.get('critique')}\n")


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")   # emoji / özel karakterde print çökmesin
    main()
