# 🔓 Paywall Bypass - Web App

Aplikacja webowa do pobierania artykułów zza paywalla z serwisów archiwizujących.

![Python](https://img.shields.io/badge/Python-3.10+-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.109+-green)
![License](https://img.shields.io/badge/License-MIT-yellow)

## ✨ Funkcje

- 🌐 Nowoczesny interfejs webowy w trybie ciemnym
- 🔍 Automatyczne przeszukiwanie wielu serwisów archiwizujących
- 🧹 Inteligentne czyszczenie treści (usuwanie reklam, nawigacji, popupów)
- 📋 Kopiowanie i pobieranie artykułów
- 📱 Responsywny design (mobile-friendly)
- 🐳 Gotowy do uruchomienia w Docker

---

## 🚀 Deploy na chmurę (DARMOWE opcje)

### Opcja 1: Railway (najprościej) ⭐

1. Wejdź na [railway.app](https://railway.app)
2. Zaloguj się przez GitHub
3. Kliknij **"New Project"** → **"Deploy from GitHub repo"**
4. Wybierz repo z tą aplikacją
5. Railway automatycznie wykryje `Procfile` i zdeployuje
6. Kliknij **"Generate Domain"** żeby dostać publiczny URL

```bash
# Lub przez CLI:
npm install -g @railway/cli
railway login
railway init
railway up
```

**Darmowy plan:** $5 kredytu miesięcznie (wystarczy na małą apkę)

---

### Opcja 2: Render

1. Wejdź na [render.com](https://render.com)
2. Kliknij **"New"** → **"Web Service"**
3. Połącz z GitHub i wybierz repo
4. Ustawienia:
   - **Runtime:** Python 3
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app:app --host 0.0.0.0 --port $PORT`
5. Kliknij **"Create Web Service"**

**Darmowy plan:** Tak, ale apka "zasypia" po 15 min nieaktywności

---

### Opcja 3: Fly.io

```bash
# Zainstaluj CLI
curl -L https://fly.io/install.sh | sh

# Zaloguj się
fly auth login

# Deploy (z folderu z aplikacją)
fly launch

# Przy kolejnych aktualizacjach:
fly deploy
```

**Darmowy plan:** 3 małe VM, 160GB transferu miesięcznie

---

### Opcja 4: Docker na własnym VPS

Jeśli masz VPS (np. z Hetzner, DigitalOcean):

```bash
# Sklonuj repo
git clone <twoje-repo>
cd web_app

# Docker Compose
docker-compose up -d

# Lub bez compose
docker build -t paywall-bypass .
docker run -d -p 8000:8000 paywall-bypass
```

Skonfiguruj nginx jako reverse proxy + certbot dla HTTPS.

---

## 🖥️ Lokalne uruchomienie

```bash
# Instalacja zależności
pip install -r requirements.txt

# Uruchomienie
python app.py
# lub
uvicorn app:app --reload
```

Otwórz http://localhost:8000

---

## 📦 Wspierane serwisy (stan na luty 2026)

| Serwis | Opis | Status |
|--------|------|--------|
| archive.ph | Archive.today - główne archiwum | ✅ Aktywny |
| archive.org | Wayback Machine | ✅ Aktywny |
| Jina Reader | AI extraction | ✅ Aktywny |
| Google Cache | Cache wyszukiwarki | ✅ Aktywny |
| RemovePaywalls | Agregator archiwów | ✅ Aktywny |
| 12ft.io | - | ❌ Zamknięty (VII 2025) |

## ⚠️ Ograniczenia

Aplikacja **nie działa** z tzw. "hard paywalls":
- Bloomberg, Wall Street Journal, The Athletic
- Substack (płatne posty), Patreon

---

## 🔧 API

### POST /api/fetch
```bash
curl -X POST https://twoja-apka.railway.app/api/fetch \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/article"}'
```

### GET /api/services
Lista dostępnych serwisów.

---

## 📁 Struktura plików

```
web_app/
├── app.py              # Główna aplikacja (backend + frontend)
├── requirements.txt    # Zależności Python
├── Procfile           # Dla Railway/Heroku
├── railway.toml       # Konfiguracja Railway
├── render.yaml        # Konfiguracja Render
├── fly.toml           # Konfiguracja Fly.io
├── Dockerfile         # Konteneryzacja
├── docker-compose.yml # Docker Compose
└── README.md          # Ten plik
```

## 📄 Licencja

MIT License

---

**Uwaga:** To narzędzie służy do celów edukacyjnych. Szanuj prawa autorskie.
