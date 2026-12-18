# CleanCampus — Smart Campus Waste Reporting & Navigation Platform

CleanCampus is a full-stack Flask + SQLite web application designed for college campuses (**Samarth Engineering College, Belhe**). Students can snap or upload a photo of a waste issue with automatic live GPS / EXIF GPS tagging, while cleaning crews and volunteers can view nearest open spots on an interactive map and follow turn-by-turn walking directions to resolve them.

## Architecture

```
CleanCampus/
├── app.py                   # Entry point
├── config.py                # App configuration & campus defaults
├── cleancampus/
│   ├── __init__.py          # Flask application factory
│   ├── db.py                # SQLite schema & demo data seeding
│   ├── utils.py             # Safe UUID image upload, Pillow EXIF GPS parser, Haversine distance, RBAC
│   └── routes/
│       ├── main.py          # Home, Report form, Live Cleanup Map, Feed, Detail, Leaderboard
│       ├── auth.py          # Sign In, Register, Sign Out
│       ├── staff.py         # Cleaner Field Queue with live GPS distance sorting & proof upload
│       ├── admin.py         # Analytics Dashboard (Chart.js), Staff Dispatch, CSV Export
│       └── api.py           # JSON REST API (/api/reports, /api/stats, /api/exif-gps, upvote)
├── static/
│   ├── css/style.css        # Responsive eco-themed UI + dark mode
│   └── js/                  # Leaflet pin picker, live OSRM/Google Maps navigation, UI helpers
├── templates/               # Jinja2 templates
└── tests/test_app.py        # Automated test suite
```

## Quick Start

```bash
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000` in your browser.

### Security Features
- Per-session CSRF tokens enforced across all state-changing requests
- Cryptographically random `SECRET_KEY` persisted outside source control (`instance/.secret_key`)
- HTTP security headers (`Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`)
- All `/api/*` endpoints hidden (`404`) from unauthenticated or unauthorized callers
- Uploaded images verified via Pillow, re-encoded, and stripped of personal EXIF metadata
- Sliding-window rate limiting on login, registration, reporting, and API endpoints

## Running Tests

```bash
python -m unittest discover -s tests -v
```
