from datetime import timedelta
import os
import secrets

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")


def _load_or_create_secret_key() -> str:
    env_key = os.environ.get("CLEANCAMPUS_SECRET_KEY")
    if env_key:
        return env_key
    os.makedirs(INSTANCE_DIR, exist_ok=True)
    key_file = os.path.join(INSTANCE_DIR, ".secret_key")
    if os.path.exists(key_file):
        with open(key_file, "r", encoding="utf-8") as f:
            existing = f.read().strip()
            if len(existing) >= 32:
                return existing
    new_key = secrets.token_hex(32)
    with open(key_file, "w", encoding="utf-8") as f:
        f.write(new_key)
    return new_key


class Config:
    SECRET_KEY = _load_or_create_secret_key()
    DATABASE_PATH = os.environ.get(
        "CLEANCAMPUS_DB_PATH",
        os.path.join(INSTANCE_DIR, "cleancampus.db"),
    )
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
    REPORT_UPLOAD_FOLDER = os.path.join(UPLOAD_FOLDER, "reports")
    RESOLVED_UPLOAD_FOLDER = os.path.join(UPLOAD_FOLDER, "resolved")
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB max upload
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    # Session & Cookie Hardening
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("CLEANCAMPUS_HTTPS", "0") == "1"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)

    # Developer & Campus Branding
    APP_DEVELOPER = "Vaishnav Gore"
    APP_VERSION = "2.0"

    # Default campus center: Samarth Engineering College, Belhe (Gat No. 28/1, Bangarwadi)
    CAMPUS_NAME = os.environ.get("CLEANCAMPUS_NAME", "Samarth Engineering College, Belhe")
    CAMPUS_ADDRESS = os.environ.get(
        "CLEANCAMPUS_ADDRESS",
        "Gat No. 28/1, Bangarwadi, Post Belhe, Tal. Junnar, Pune 412410",
    )
    CAMPUS_LAT = float(os.environ.get("CLEANCAMPUS_CAMPUS_LAT", "19.118187"))
    CAMPUS_LNG = float(os.environ.get("CLEANCAMPUS_CAMPUS_LNG", "74.174388"))

    CAMPUS_AREAS = [
        "Hostel",
        "Canteen",
        "Parking",
        "Corridor",
        "Campus Gate",
        "Academic Block",
        "Library",
        "Sports Ground",
        "Workshop",
    ]
    WASTE_CATEGORIES = [
        "Overflowing Bin",
        "Litter / Plastic",
        "Food / Organic Waste",
        "Drainage / Waterlogging",
        "Hazardous / E-Waste",
        "Damaged Bin",
        "Other",
    ]
    SEVERITY_LEVELS = ["Low", "Medium", "High", "Urgent"]
    STATUS_LEVELS = ["Pending", "Assigned", "In Progress", "Resolved", "Rejected"]
