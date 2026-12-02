"""Aşama 5: Telegram botu - fikirleri gönder, puan ve yorumları topla.

  python bot.py send     -> son üretimin gönderilmemiş fikirlerini 1-5 butonlarıyla gönder
  python bot.py listen   -> butona basınca puanı, mesaja reply yazınca yorumu kaydet (Ctrl+C ile dur)

Akış (send):    ideas tablosu -> HTML mesaj + inline butonlar -> POST /sendMessage -> message_id'yi sakla
Akış (listen):  GET /getUpdates (long polling) -> callback_query = puan | reply = yorum -> feedback tablosu
"""
import html
import json
import os
import sys
import time

import requests
from dotenv import load_dotenv

import db

load_dotenv()
API = f"https://api.telegram.org/bot{os.getenv('TELEGRAM_BOT_TOKEN')}"
CHAT_ID = int(os.getenv("TELEGRAM_CHAT_ID"))   # sadece bu sohbeti dinle (güvenlik)


def tg(method, **params):
    """Bot API çağrısı. URL'de token olduğu için URL'yi ASLA yazdırmıyoruz."""
    r = requests.post(f"{API}/{method}", json=params, timeout=40)
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram {method} hatası: {data.get('description')}")
    return data["result"]


def tg_optional(method, **params):
    """Başarısız olması önemsiz çağrılar (buton güncelle, 'yükleniyor'u kapat).
    Örn. aynı puana 2. kez basınca 'message is not modified' hatası gelir -> yok say."""
    try:
        tg(method, **params)
    except RuntimeError as e:
        print(f"   (önemsiz) {e}")


# ---------------------------------------------------------------- SEND

def rating_keyboard(idea_id, chosen=None):
    """1-5 butonları. callback_data: butona basınca bota geri gelecek gizli metin (max 64 byte)."""
    buttons = [{"text": f"✅ {n}" if n == chosen else str(n),
                "callback_data": f"rate:{idea_id}:{n}"} for n in range(1, 6)]
    return {"inline_keyboard": [buttons]}   # liste içinde liste: satırlar -> butonlar


def format_idea(x):
    e = lambda s: html.escape(str(s or "-"))   # <, >, & karakterleri HTML'i bozmasın
    d = json.loads(x["details"] or "{}")
    lines = [
        f"<b>{e(x['name'])}</b>  ·  {e(x['business_type'])}",
        # s_fit varsa (kurucu profili kullanıldıysa) toplam 25 üzerinden
        f"🤖 {x['score']}/{25 if x['s_fit'] is not None else 20}  "
        f"(P{x['s_problem']} Ö{x['s_pay']} F{x['s_edge']} Y{x['s_build']}"
        f"{' Uyum' + str(x['s_fit']) if x['s_fit'] is not None else ''})"
        f"  ·  📊 {x['cluster_size']} post, {x['cluster_sources']} topluluk  ·  güven: {e(x['confidence'])}",
        "",
        f"👥 <b>Kitle:</b> {e(x['audience'])}",
        f"😣 <b>Problem:</b> {e(x['problem'])}",
        f"💡 <b>Çözüm:</b> {e(x['solution'])}",
        f"⚔️ <b>Rakip:</b> {e(x['competitor'])} → {e(x['edge'])}",
        f"🛠 <b>MVP:</b> {e(x['mvp'])}",
        f"🛑 <b>Neden yapmamalı:</b> {e(d.get('why_not'))}",
        f"🧐 <b>Eleştirmen:</b> <i>{e(x['critique'])}</i>",
    ]
    urls = d.get("evidence_urls") or []
    if urls:
        links = " ".join(f'<a href="{html.escape(u)}">[{i}]</a>' for i, u in enumerate(urls[:5], 1))
        lines.append(f"🔗 Kanıt: {links}")
    lines.append("\n<i>Puan ver ↓  ·  Yorum için bu mesaja yanıt (reply) yaz</i>")
    return "\n".join(lines)


def send():
    with db.connect() as conn:
        # En son üretim gününün, henüz gönderilmemiş (tg_message_id boş) seçili fikirleri
        ideas = conn.execute("""
            SELECT * FROM ideas
            WHERE selected = 1 AND tg_message_id IS NULL
              AND run_date = (SELECT MAX(run_date) FROM ideas)
            ORDER BY score DESC
        """).fetchall()
    if not ideas:
        print("Gönderilecek yeni fikir yok.")
        return

    tg("sendMessage", chat_id=CHAT_ID,
       text=f"🌅 <b>{ideas[0]['run_date']}</b> · {len(ideas)} fikir", parse_mode="HTML")
    for x in ideas:
        msg = tg("sendMessage", chat_id=CHAT_ID, text=format_idea(x), parse_mode="HTML",
                 reply_markup=rating_keyboard(x["id"]), disable_web_page_preview=True)
        # message_id'yi sakla: reply gelince "bu hangi fikirdi?" sorusunu bununla cevaplayacağız
        with db.connect() as conn:
            conn.execute("UPDATE ideas SET tg_message_id = ? WHERE id = ?",
                         (msg["message_id"], x["id"]))
        print(f"Gönderildi: {x['name']}")
        time.sleep(0.5)   # Telegram sınırı: aynı sohbete saniyede ~1 mesaj


# ---------------------------------------------------------------- LISTEN

def save_rating(idea_id, rating):
    with db.connect() as conn:
        # Upsert: ilk puansa ekle, değilse sadece puanı güncelle (yorum kalsın)
        conn.execute("""
            INSERT INTO feedback (idea_id, rating, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(idea_id) DO UPDATE SET rating = excluded.rating, updated_at = excluded.updated_at
        """, (idea_id, rating, int(time.time())))


def save_comment(idea_id, comment):
    with db.connect() as conn:
        conn.execute("""
            INSERT INTO feedback (idea_id, comment, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(idea_id) DO UPDATE SET
                comment = COALESCE(feedback.comment || '\n', '') || excluded.comment,
                updated_at = excluded.updated_at
        """, (idea_id, comment, int(time.time())))   # COALESCE: birden fazla yorum alt alta eklenir


def handle(update):
    # 1) Butona basıldı
    if "callback_query" in update:
        q = update["callback_query"]
        if q["message"]["chat"]["id"] != CHAT_ID:
            return   # başkasının sohbeti -> yok say
        _, idea_id, rating = q["data"].split(":")   # "rate:12:4" -> ["rate", "12", "4"]
        save_rating(int(idea_id), int(rating))
        # answerCallbackQuery: butondaki "yükleniyor" dönmesini durdurur + küçük bildirim
        tg_optional("answerCallbackQuery", callback_query_id=q["id"], text=f"{rating}/5 kaydedildi")
        # Butonları güncelle: seçilen puanın yanına ✅
        tg_optional("editMessageReplyMarkup", chat_id=CHAT_ID,
                    message_id=q["message"]["message_id"],
                    reply_markup=rating_keyboard(int(idea_id), int(rating)))
        print(f"Puan: fikir #{idea_id} -> {rating}/5")

    # 2) Bir fikir mesajına reply olarak yorum yazıldı
    elif "message" in update:
        m = update["message"]
        if m["chat"]["id"] != CHAT_ID:
            return
        replied = m.get("reply_to_message")
        if not replied or not m.get("text"):
            tg("sendMessage", chat_id=CHAT_ID,
               text="Yorum için bir fikir mesajına yanıt (reply) olarak yaz.")
            return
        with db.connect() as conn:
            row = conn.execute("SELECT id, name FROM ideas WHERE tg_message_id = ?",
                               (replied["message_id"],)).fetchone()
        if row:
            save_comment(row["id"], m["text"])
            tg("sendMessage", chat_id=CHAT_ID, text=f"📝 Yorum kaydedildi: {row['name']}",
               reply_to_message_id=m["message_id"])
            print(f"Yorum: fikir #{row['id']} -> {m['text'][:60]}")


def listen():
    print("Dinleniyor... (durdurmak için Ctrl+C)")
    offset = None
    while True:
        try:
            # Long polling: Telegram yeni bir şey olana kadar 30 sn'ye kadar cevabı bekletir.
            # Böylece her saniye sormak yerine az ve anlık istek atarız.
            updates = tg("getUpdates", offset=offset, timeout=30,
                         allowed_updates=["message", "callback_query"])
            for u in updates:
                # offset'i İŞLEMEDEN ÖNCE ilerlet: bir update hata verse bile bir daha gelmez.
                # (Önceden sonra ilerletiyorduk -> hatalı update kuyruğun başında sonsuza dek
                #  tekrar geldi ve arkasındaki tüm tıklamaları kilitledi: "zehirli mesaj")
                offset = u["update_id"] + 1
                try:
                    handle(u)
                except Exception as e:
                    print(f"Update atlandı ({u['update_id']}): {e}")
        except KeyboardInterrupt:
            print("Durduruldu.")
            break
        except Exception as e:
            print(f"Hata (5 sn sonra devam): {e}")
            time.sleep(5)


if __name__ == "__main__":
    if sys.stdout is None:
        # pythonw.exe (Görev Zamanlayıcı, penceresiz): ekran yok -> çıktıyı log dosyasına yönlendir.
        # Çalışma klasörünü de sabitle (data.db ve .env yanlış yerde aranmasın).
        os.chdir(os.path.dirname(os.path.abspath(__file__)))
        os.makedirs("logs", exist_ok=True)
        sys.stdout = sys.stderr = open(os.path.join("logs", "bot.log"), "a", encoding="utf-8",
                                       buffering=1)   # buffering=1: her satırı hemen yaz
    else:
        sys.stdout.reconfigure(encoding="utf-8")
    db.init_db()
    db.migrate()
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "send":
        send()
    elif mode == "listen":
        listen()
    else:
        print("Kullanım: python bot.py send | listen")
