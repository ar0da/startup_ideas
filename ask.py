"""Aşama 1: Ollama'ya soru sor, cevabı yazdır.

Akış:  input() -> payload (Python dict) -> HTTP POST (JSON) -> Ollama -> JSON cevap -> metin
"""
import requests

URL = "http://localhost:11434/api/chat"   # Ollama'nın lokal sunucusu
MODEL = "qwen3.5:4b"

# System mesajı: modelin "rolünü" belirler, her soruda en başa eklenir.
SYSTEM = "Sen bir startup analistisin. Türkçe, kısa ve net cevap ver."
# Deneme: "Sen alaycı bir yatırımcısın, her fikri eleştir" -> cevap tamamen değişti.
# Aşama 4'te bu rolü "eleştirmen" olarak kullanacağız.


def ask(prompt, system=SYSTEM):
    # Python dict -> requests bunu otomatik JSON'a çevirip gönderir (json=...)
    payload = {
        "model": MODEL,
        "stream": False,   # cevabı parça parça değil, tek seferde al
        "think": False,    # uzun "düşünme" metnini kapat -> ~40 kat hızlı
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
    }
    r = requests.post(URL, json=payload, timeout=300)
    r.raise_for_status()           # HTTP hatası varsa (404, 500...) burada patlasın
    data = r.json()                # gelen JSON -> Python dict
    return data["message"]["content"]   # curl'de gördüğümüz alan


if __name__ == "__main__":
    # Bu blok sadece "python ask.py" ile çalıştırınca çalışır,
    # başka dosya "from ask import ask" yapınca çalışmaz.
    print(ask(input("Soru: ")))
