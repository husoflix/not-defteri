# Ortak Not Defterimiz

3 (veya daha fazla) arkadaşın ortak kullanacağı, mobil öncelikli koyu tema not defteri, market alışveriş listesi ve masraf paylaşım uygulaması.

## Özellikler

- **Profil Seçimi & Oturum:** Açılış ekranında **Hüseyin**, **Dalton**, **Ata** profilleri (isteğe bağlı 4 haneli PIN koruması, `HttpOnly` oturum cookie).
- **Ortak Alınacaklar:** Anlık senkronize alışveriş listesi (SSE). İşaretlenmeyen aktif ürünler **24 saat** sonra sunucu tarafında otomatik arşivlenir (satın alınmış sayılmaz) ve istendiğinde geri alınabilir.
- **Alınmışlar & Kuruş Hassas Bölüşüm:** Alışveriş tamamlandığında toplam tutar seçili kişiler arasında tam sayı kuruş bazında kayıpsız bölünür.
- **Ödenecekler & Kısmi Ödeme:** Kim kime ne kadar borçlu otomatik hesaplanır; kısmi ödemeler desteklenir.
- **Aylık Raporlar & Harcama Geçmişi:** Ay, kişi ve arama bazlı filtreleme ve özetler.
- **Ortak Not Defteri:** Sabitlenebilen ortak notlar.
- **Kişiler & Davet Kodu:** Yeni kişi ekleme/çıkarma (geçmiş harcamaları bozmadan) ve davet koduyla katılım.

## Yerel Kurulum ve Çalıştırma

1. Sanal ortamı oluşturup bağımlılıkları yükleyin:
   ```bash
   python3.12 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
2. `.env.example` dosyasını `.env` olarak kopyalayıp kendi bilgilerinizi girin:
   ```env
   TURSO_DATABASE_URL=libsql://veritabani-adiniz.turso.io
   TURSO_AUTH_TOKEN=your-turso-token
   APP_SECRET_KEY=uzun-rastgele-bir-anahtar
   ```
3. Uygulamayı başlatın:
   ```bash
   .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
   ```
4. Tarayıcıda açın: `http://127.0.0.1:8000` (aynı Wi-Fi'deki telefonunuzdan `http://<bilgisayar-ip>:8000`).

## Testler

```bash
.venv/bin/python -m pytest -v
.venv/bin/python -m tests.verify_turso_live
```

## Render.com ile Canlıya Alma

1. Bu depoyu GitHub'a pushlayın.
2. [Render.com](https://render.com) üzerinde **New + → Blueprint** (veya **Web Service**) seçip repoyu bağlayın (`render.yaml` hazırdır).
3. Environment Variables alanına `TURSO_DATABASE_URL` ve `TURSO_AUTH_TOKEN` değerlerini ekleyin (`APP_SECRET_KEY` otomatik üretilir).
4. Deploy tamamlandığında verilen HTTPS linkini iPhone/Android tarayıcınızdan **Ana Ekrana Ekle** ile uygulama gibi kullanabilirsiniz.
