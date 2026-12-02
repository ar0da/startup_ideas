"""Aşama 4 hazırlık: Exchange API bağlantısını test et ve modelleri listele.

Akış:  .env -> (dotenv) -> ortam değişkenleri -> OpenAI istemcisi -> GET /models -> model listesi
Kredi harcamaz: model listesini istemek ücretsiz.
"""
import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()   # .env dosyasını okuyup içindekileri ortam değişkeni yapar

key = os.getenv("EXCHANGE_API_KEY")
base_url = os.getenv("EXCHANGE_BASE_URL")

# Anahtarın kendisini ASLA yazdırmıyoruz, sadece var mı yok mu
print("EXCHANGE_API_KEY :", "var" if key else "YOK! .env'i kontrol et")
print("EXCHANGE_BASE_URL:", base_url or "YOK! .env'i kontrol et")
if not (key and base_url):
    raise SystemExit()

# base_url: isteklerin gideceği yer (OpenAI değil, Exchange)
client = OpenAI(api_key=key, base_url=base_url)

models = sorted(m.id for m in client.models.list())
print(f"\n{len(models)} model bulundu. DeepSeek / Kimi olanlar:")
for m in models:
    if "deepseek" in m.lower() or "kimi" in m.lower():
        print("  ", m)

# İlk sohbet isteği (POST /chat/completions)
model = os.getenv("EXCHANGE_MODEL")
if model:
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": "Tek cümleyle: startup nedir?"}],
    )
    # Ollama: data["message"]["content"]
    # OpenAI formatı: resp.choices[0].message.content  (birden fazla cevap istenebildiği için liste)
    print(f"\n[{model}] cevap:", resp.choices[0].message.content)
    # usage: kaç token harcandı -> ücretli modelde fatura buna göre kesilir
    print("token:", resp.usage.prompt_tokens, "girdi +", resp.usage.completion_tokens, "çıktı")
