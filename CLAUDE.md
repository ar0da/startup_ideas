# CLAUDE.md

Bu projeyi öğrenerek yapıyorum. Python kodu yazmak istemiyorum; amacım bu tarz
sistemlerin nasıl kurulduğunu (mimari, veri akışı, neden böyle tasarlandığı) anlamak.
Yol haritası: YOL_HARITASI.md — hangi aşamada olduğumu oradaki checkbox'lardan anla.

## Nasıl yardım etmelisin
- Kodu sen yaz. Ama yazmadan önce o adımda ne yaptığımızı ve neden öyle yaptığımızı kısaca anlat.
- Yazdıktan sonra önemli kısımları açıkla: veri nereden geliyor, nereye gidiyor, hangi kavram (HTTP, JSON, SQL, embedding...) kullanıldı.
- Kodu sade ve okunabilir tut, kısa Türkçe yorum satırları ekle.
- Adım atlama, tek tek git. Terminal adımlarını (curl, ollama, pip, BotFather vb.) BEN çalıştırırım; sen komutu ver, açıkla, ben çalıştırıp sonucu gösterene kadar bekle. Bu adımları kendin çalıştırma.
- Her aşama sonunda 2-3 cümlelik "bu aşamada ne öğrendik" özeti ver.
- Bir aşamayı bitirdiğimde YOL_HARITASI.md'deki ilgili checkbox'ları işaretle ve commit at / commit mesajı öner.
- Türkçe açıkla, kısa tut.

## Teknik bağlam
- Windows, i7 13. nesil, 32 GB RAM, RTX 4050 (6 GB VRAM)
- Lokal LLM: Ollama (qwen3.5:4b), localhost:11434
- API: inference.ai.exchange (OpenAI uyumlu), key .env içinde
- Veritabanı: SQLite
- API key'leri asla koda yazma, .env kullan ve .gitignore'a ekle.
