# CleanCampus — Smart Campus Waste Reporting & Navigation Platform

**Developed by Vaishnav Gore** · *Samarth Engineering College, Belhe*

CleanCampus is a full-stack Flask + SQLite web application and installable Progressive Web App (PWA / Android WebView APK ready) designed for smart campus sanitation management. Students can snap or upload waste photos with automatic live GPS or EXIF GPS extraction, while cleaning crews navigate to exact locations with turn-by-turn walking routes and upload Before/After cleanup proof.

## Key Features

- **Botanical Olive & Warm Cream UI (Web + Mobile APK):** Responsive desktop workspace with live home campus mini-map, curved mobile olive location header, interactive action sheets, dark mode, and GPU-accelerated live motion.
- **Dual GPS Location Capture:** Browser live GPS lock with accuracy radius, automatic Pillow in-memory EXIF GPS parsing on uploaded photos, and interactive Leaflet map pin adjustment.
- **Before / After Cleanup Proof & Comparison Slider:** Staff upload verified cleanup proof photos; ticket detail pages feature an interactive Before/After comparison slider and full audit timeline.
- **Nearest-First Cleanup Navigation:** Haversine distance sorting and OSRM walking route guidance with one-tap Google Maps handoff.
- **Eco-Points & Impact Profile (`/profile`, `/leaderboard`):** Gamified Eco-Tier progression (`Seedling` → `Green Scout` → `Eco-Guardian` → `Campus Champion`) for students and cleaning crews.
- **Admin Command & Analytics (`/admin/`):** Chart.js area/category/status analytics, ticket dispatch, team user management, and CSV export.
- **Project Showcase & Health Check (`/about`, `/healthz`):** Live project architecture page and cloud-ready `/healthz` health check endpoint.

## Project Structure

```
CleanCampus/
├── app.py                   # WSGI / local entry point (PORT & HOST env aware)
├── config.py                # App configuration, campus coordinates & branding
├── Procfile                 # Gunicorn process file for cloud deployment
├── render.yaml              # One-click Render Web Service blueprint
├── .env.example             # Sample production environment variables
├── requirements.txt         # Python dependencies
├── cleancampus/
│   ├── __init__.py          # Flask application factory, CSRF & security headers
│   ├── db.py                # SQLite schema (WAL mode + FK) & demo seeding
│   ├── utils.py             # Pillow image verification, EXIF GPS, Haversine, RBAC
│   └── routes/
│       ├── main.py          # Home + Mini-Map, Report, Live Map, Feed, Detail, Profile, About, /healthz
│       ├── auth.py          # Sign In, Student Register, Change Password, Sign Out
│       ├── staff.py         # Cleaner Field Queue with GPS distance sorting & proof upload
│       ├── admin.py         # Analytics Dashboard, Crew Dispatch, Team Accounts, CSV Export
│       └── api.py           # Role-protected JSON APIs (/api/reports, /api/stats, upvote, exif-gps)
├── static/
│   ├── css/style.css        # Botanical Olive & Cream design system + dark mode + animations
│   ├── js/                  # Map picker, OSRM route navigation, sliders, count-up & PWA
│   ├── manifest.webmanifest # PWA install metadata
│   └── sw.js                # Offline shell service worker
├── templates/               # Jinja2 templates (Web + Mobile APK layouts)
└── tests/test_app.py        # Automated security & feature test suite
```

## Security Highlights

- Per-session HMAC-verified CSRF tokens enforced on all state-changing requests
- `SECRET_KEY` persisted securely outside source control (`CLEANCAMPUS_SECRET_KEY` or `instance/.secret_key`)
- HTTP security headers (`Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`)
- All `/api/*` routes hidden (`404`) from unauthenticated or unauthorized callers
- Uploaded images verified via Pillow, re-encoded, and stripped of personal EXIF metadata
- Sliding-window rate limiting on auth, reporting, and API endpoints

## Local Quick Start

```bash
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000` in your browser.

## Live Cloud Deployment (Render / Railway / VPS)

1. Push this repository to GitHub (`https://github.com/vaishnavgore/CleanCampus`).
2. Create a new **Web Service** on **Render** (uses [`render.yaml`](render.yaml) automatically) or **Railway** (uses [`Procfile`](Procfile)):
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app --workers 2 --threads 4 --bind 0.0.0.0:$PORT --timeout 60`
   - **Health Check Path:** `/healthz`
3. Set environment variables (see `.env.example`):
   - `CLEANCAMPUS_SECRET_KEY` (strong random secret)
   - `CLEANCAMPUS_HTTPS=1`
   - *(Recommended for persistent data)* Mount a persistent disk and point `CLEANCAMPUS_DB_PATH` to it.
4. Once live over HTTPS, open the URL on Android Chrome and tap **Install App** (or point your TWA / WebView APK to the live HTTPS URL).

## Running Automated Tests

```bash
python -m unittest discover -s tests -v
```
