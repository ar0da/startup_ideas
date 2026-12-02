"""Embedding + cosine similarity deneyi.

Akış:  5 cümle -> Ollama /api/embed (tek istekte hepsi) -> 5 vektör (768 sayı)
       -> her birinin 1. cümleye cosine benzerliği
"""
import math
import requests

URL = "http://localhost:11434/api/embed"

SENTENCES = [
    "unpaid invoices are killing my cash flow",          # referans
    "clients pay me 90 days late",                       # aynı anlam, farklı kelimeler
    "müşteriler faturalarımı geç ödüyor",                 # aynı anlam, TÜRKÇE
    "my Shopify store gets no traffic",                  # iş problemi ama farklı konu
    "Google Authenticator stopped opening after update", # alakasız
]


def embed(texts):
    # nomic-embed-text görev öneki ister: "clustering: " -> gruplama için optimize vektör
    payload = {"model": "nomic-embed-text", "input": ["clustering: " + t for t in texts]}
    r = requests.post(URL, json=payload, timeout=60)
    r.raise_for_status()
    return r.json()["embeddings"]   # liste içinde liste: her metne bir vektör


def cosine(a, b):
    # cos(açı) = (a·b) / (|a| * |b|)  -> 1: aynı yön, 0: ilgisiz, -1: zıt
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    return dot / (norm_a * norm_b)


if __name__ == "__main__":
    vectors = embed(SENTENCES)
    print(f"{len(vectors)} vektör, her biri {len(vectors[0])} boyutlu.\n")
    print(f'Referans: "{SENTENCES[0]}"\n')
    for text, vec in zip(SENTENCES[1:], vectors[1:]):
        sim = cosine(vectors[0], vec)
        bar = "#" * int(sim * 30)   # görsel çubuk (█ cp1254'te yok -> çöküyordu)
        print(f"{sim:.3f} {bar:<30} {text}")
