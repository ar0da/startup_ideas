"""Aşama 5 hazırlık: Bot token'ını test et ve senin chat_id'ni bul.

Akış:  .env (token) -> GET /getMe (token doğru mu?) -> GET /getUpdates (bota gelen mesajlar)
       -> mesajı gönderenin chat_id'si -> bunu .env'e TELEGRAM_CHAT_ID olarak yazacaksın
"""
import os

import requests
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    raise SystemExit("TELEGRAM_BOT_TOKEN .env'de yok!")

# Bot API'nin her metodu aynı kalıpta: https://api.telegram.org/bot<TOKEN>/<METOD>
API = f"https://api.telegram.org/bot{TOKEN}"

# 1) getMe: "ben kimim?" -> token doğruysa botun bilgileri döner
me = requests.get(f"{API}/getMe", timeout=10).json()
if not me["ok"]:
    raise SystemExit(f"Token hatalı: {me.get('description')}")
print(f"Bot: @{me['result']['username']} ({me['result']['first_name']})\n")

# 2) getUpdates: bota gelen ve henüz "okundu" işaretlenmemiş mesajlar
updates = requests.get(f"{API}/getUpdates", timeout=10).json()["result"]
if not updates:
    print("Hiç mesaj yok. Telegram'da bota /start yaz ve tekrar çalıştır.")

chats = {}
for u in updates:
    msg = u.get("message")
    if msg:
        chat = msg["chat"]
        chats[chat["id"]] = chat.get("first_name") or chat.get("title")

for chat_id, name in chats.items():
    print(f"chat_id: {chat_id}  ({name})")
    print(f"-> .env'e ekle:  TELEGRAM_CHAT_ID={chat_id}")
