# Ortak Not Defterimiz

3 (veya daha fazla) arkadaşın ortak kullanacağı, mobil öncelikli koyu tema not defteri, market alışveriş listesi ve masraf paylaşım uygulaması.

## Mimari

- **`frontend/`**: GitHub Pages uyumlu, göreli yollarla (`./`) çalışan statik arayüz kaynağı. API adresi `frontend/config.js` üzerinden yönetilir; hiçbir gizli anahtar, token veya `.env` bilgisi içermez.
- **`docs/`**: `scripts/build_pages.py` tarafından `frontend/` klasöründen üretilen GitHub Pages yayın klasörü (`/not-defteri/` alt yolunda çalışır).
- **`app/`**: FastAPI + Turso (libSQL) backend API (CORS + `X-Session-Token` + `HttpOnly` cookie + SSE canlı senkronizasyon + 24 saatlik otomatik arşivleme).
- **`render.yaml`**: Render.com backend servis yapılandırması.
- **`.github/workflows/deploy-pages.yml`**: GitHub Actions otomatik GitHub Pages deploy iş akışı.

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
   CORS_ORIGINS=https://husoflix.github.io,http://127.0.0.1:8000,http://localhost:8000
   ```
3. Uygulamayı başlatın (aynı sunucu yerelde hem `frontend/` hem `/api` uçlarını sunar):
   ```bash
   .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
   ```
4. Tarayıcıda açın: `http://127.0.0.1:8000` (aynı Wi-Fi'deki telefonunuzdan `http://<bilgisayar-ip>:8000`).

## GitHub Pages Yayın Klasörünü Üretme

```bash
API_BASE_URL=https://not-defteri-zeta.vercel.app .venv/bin/python scripts/build_pages.py
```

Bu komut `docs/` klasörünü oluşturur, `API_BASE_URL` değerini `docs/config.js` içine yazar, `.nojekyll` ve `404.html` dosyalarını ekler ve gizli bilgi taraması yapar.

## Canlıya Alma

### 1. Backend + Frontend (Vercel — Ana Canlı Adres)
1. Vercel projenizin **Settings → Environment Variables** bölümüne aşağıdaki değişkenleri ekleyin:
   - `TURSO_DATABASE_URL`
   - `TURSO_AUTH_TOKEN`
   - `APP_SECRET_KEY` (uzun rastgele bir anahtar)
   - `CORS_ORIGINS` (isteğe bağlı, ör. `https://not-defteri-zeta.vercel.app,https://husoflix.github.io`)
2. Değişkenleri ekledikten sonra **Redeploy** yapın.
3. `https://not-defteri-zeta.vercel.app/api/health` adresinden `db_mode: "turso"` ve `ok: true` döndüğünü doğrulayın.
   - Vercel gibi serverless ortamlarda `TURSO_DATABASE_URL` / `TURSO_AUTH_TOKEN` eksikse uygulama sessizce bellek içi SQLite'a düşmek yerine `503` döndürür; böylece oturum kaybı ve rastgele profil ID hataları yaşanmaz.
   - Serverless modda `/api/events` kısa yanıtla `poll` moduna geçerek otomatik senkronizasyonu zaman aşımına düşmeden sürdürür.

### 2. Alternatif Backend (Render.com)
1. [Render.com](https://render.com) üzerinde **New + → Blueprint** (veya **Web Service**) seçip `husoflix/not-defteri` reposunu bağlayın.
2. Environment Variables alanına girin:
   - `TURSO_DATABASE_URL`
   - `TURSO_AUTH_TOKEN`
   - `CORS_ORIGINS` = `https://not-defteri-zeta.vercel.app,https://husoflix.github.io,http://127.0.0.1:8000,http://localhost:8000`
   - `PYTHON_VERSION` = `3.12.7`
   - `APP_SECRET_KEY` (otomatik üretilir)

### 3. Statik Frontend (GitHub Pages — İsteğe Bağlı)
1. GitHub reposunda **Settings → Pages → Build and deployment → Source** seçeneğini **GitHub Actions** yapın.
2. Backend URL'niz `https://not-defteri-zeta.vercel.app` adresinden farklıysa **Settings → Secrets and variables → Actions → Variables** altında `API_BASE_URL` değişkenini ekleyin.
3. `main` branch'e yapılan her `frontend/` güncellemesi (veya manuel **Actions → Deploy GitHub Pages → Run workflow**) `docs/` klasörünü otomatik yayınlar.

## Testler

```bash
.venv/bin/python -m pytest -v
.venv/bin/python -m tests.verify_turso_live
```
