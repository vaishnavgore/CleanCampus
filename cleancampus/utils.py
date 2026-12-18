from collections import defaultdict, deque
from functools import wraps
import hmac
from io import BytesIO
import math
import os
import secrets
import time
import uuid
from datetime import datetime
from typing import Optional, Tuple

from flask import abort, current_app, flash, g, redirect, request, session, url_for
from PIL import ExifTags, Image, ImageOps
from werkzeug.utils import secure_filename

from .db import get_db

# Simple in-memory sliding-window rate limiter store: {(bucket, ip): deque[timestamps]}
_RATE_BUCKETS = defaultdict(deque)
MAX_IMAGE_PIXELS = 25_000_000  # Prevent decompression bomb attacks
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


def reset_rate_limits() -> None:
    """Clear in-memory rate limit buckets (useful for isolated tests)."""
    _RATE_BUCKETS.clear()


def get_client_ip() -> str:
    """Return remote client IP address."""
    return request.remote_addr or "127.0.0.1"


def check_rate_limit(bucket: str, limit: int, window_seconds: int) -> bool:
    """Return True if request is allowed, False if rate limit exceeded."""
    if current_app.config.get("DISABLE_RATE_LIMIT"):
        return True
    now = time.monotonic()
    key = (bucket, get_client_ip())
    q = _RATE_BUCKETS[key]
    cutoff = now - window_seconds
    while q and q[0] < cutoff:
        q.popleft()
    if len(q) >= limit:
        return False
    q.append(now)
    return True


def rate_limit(bucket: str, limit: int = 20, window_seconds: int = 60):
    """Decorator to throttle repeated requests per IP address."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not check_rate_limit(bucket, limit, window_seconds):
                abort(429)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def get_csrf_token() -> str:
    """Return or generate a per-session CSRF token."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def verify_csrf_token() -> bool:
    """Validate CSRF token from form body or X-CSRF-Token header."""
    if current_app.config.get("WTF_CSRF_ENABLED") is False:
        return True
    expected = session.get("_csrf_token")
    if not expected:
        return False
    supplied = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
    return bool(supplied) and hmac.compare_digest(expected, supplied)


def allowed_file(filename: str) -> bool:
    """Return True if the filename has an allowed image extension."""
    if not filename or "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in current_app.config["ALLOWED_EXTENSIONS"]


def save_uploaded_image(file_storage, target_folder: str) -> str:
    """Verify image content via Pillow, strip EXIF metadata by re-encoding, and save safely."""
    if not file_storage or not file_storage.filename:
        return ""
    original = secure_filename(file_storage.filename)
    if not allowed_file(original):
        raise ValueError("Unsupported image format. Please upload PNG, JPG, JPEG, or WEBP.")

    raw_bytes = file_storage.read()
    file_storage.stream.seek(0)
    if not raw_bytes:
        raise ValueError("Uploaded image file is empty.")

    try:
        with Image.open(BytesIO(raw_bytes)) as probe:
            probe.verify()
        with Image.open(BytesIO(raw_bytes)) as img:
            fmt = (img.format or "").upper()
            if fmt not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Invalid image content. Only JPEG, PNG, and WEBP images are permitted.")
            # Apply EXIF orientation then re-encode without any EXIF/metadata
            clean_img = ImageOps.exif_transpose(img)
            if fmt == "JPEG" and clean_img.mode not in ("RGB", "L"):
                clean_img = clean_img.convert("RGB")
            ext = "jpg" if fmt == "JPEG" else fmt.lower()
            os.makedirs(target_folder, exist_ok=True)
            unique_name = f"{uuid.uuid4().hex[:16]}.{ext}"
            out_path = os.path.join(target_folder, unique_name)
            save_kwargs = {"quality": 85, "optimize": True} if fmt in ("JPEG", "WEBP") else {"optimize": True}
            clean_img.save(out_path, format=fmt, **save_kwargs)
            return unique_name
    except ValueError:
        raise
    except Exception:
        raise ValueError("Invalid or corrupted image file.")


def _rational_to_float(val) -> float:
    """Convert a Pillow EXIF rational/IFDRational or tuple into float."""
    try:
        return float(val)
    except (TypeError, ValueError):
        if isinstance(val, tuple) and len(val) == 2 and val[1]:
            return float(val[0]) / float(val[1])
        raise


def _dms_to_decimal(dms, ref: str) -> Optional[float]:
    """Convert EXIF degrees/minutes/seconds + N/S/E/W ref to decimal degrees."""
    if not dms or len(dms) != 3:
        return None
    deg = _rational_to_float(dms[0])
    mins = _rational_to_float(dms[1])
    secs = _rational_to_float(dms[2])
    decimal = deg + (mins / 60.0) + (secs / 3600.0)
    if ref in ("S", "W"):
        decimal = -decimal
    return round(decimal, 6)


def extract_exif_gps(raw_bytes: bytes) -> Optional[Tuple[float, float]]:
    """Extract decimal (latitude, longitude) from image EXIF GPSInfo if present."""
    if not raw_bytes:
        return None
    try:
        img = Image.open(BytesIO(raw_bytes))
        exif = img.getexif()
        if not exif:
            return None

        gps_tag_id = None
        for tag_id, name in ExifTags.TAGS.items():
            if name == "GPSInfo":
                gps_tag_id = tag_id
                break

        gps_raw = exif.get_ifd(gps_tag_id) if gps_tag_id and hasattr(exif, "get_ifd") else None
        if not gps_raw and gps_tag_id:
            gps_raw = exif.get(gps_tag_id)
        if not gps_raw or not isinstance(gps_raw, dict):
            return None

        gps_data = {ExifTags.GPSTAGS.get(k, k): v for k, v in gps_raw.items()}
        lat = _dms_to_decimal(gps_data.get("GPSLatitude"), gps_data.get("GPSLatitudeRef", "N"))
        lng = _dms_to_decimal(gps_data.get("GPSLongitude"), gps_data.get("GPSLongitudeRef", "E"))
        if lat is None or lng is None:
            return None
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            return None
        return lat, lng
    except Exception:
        return None


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate great-circle distance in meters between two GPS coordinates."""
    r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def generate_ticket_code(db) -> str:
    """Generate sequential human-readable ticket code such as CC-2026-0006."""
    year = datetime.now().year
    row = db.execute("SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM reports").fetchone()
    return f"CC-{year}-{row['next_id']:04d}"


def get_current_user():
    """Load the logged-in user row from session and cache on g.current_user."""
    if hasattr(g, "current_user"):
        return g.current_user
    user_id = session.get("user_id")
    if not user_id:
        g.current_user = None
        return None
    user = get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        session.pop("user_id", None)
    g.current_user = user
    return user


def login_required(view):
    """Redirect unauthenticated visitors to the login page."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if get_current_user() is None:
            flash("Please sign in to access this page.", "warning")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    """Restrict route access to users having one of the specified roles."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = get_current_user()
            if user is None:
                flash("Please sign in to continue.", "warning")
                return redirect(url_for("auth.login"))
            if user["role"] not in roles:
                flash("You do not have permission to access that section.", "danger")
                return redirect(url_for("main.index"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def api_auth_required(*roles):
    """Hide API endpoints from unauthenticated or unauthorized callers by returning 404."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = get_current_user()
            if user is None:
                abort(404)
            if roles and user["role"] not in roles:
                abort(404)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def format_dt(iso_value: str) -> str:
    """Format an ISO timestamp into a concise display string."""
    if not iso_value:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_value)
        return dt.strftime("%d %b %Y, %I:%M %p")
    except ValueError:
        return iso_value


def log_activity(db, report_id: int, actor_name: str, action: str, note: str = "") -> None:
    """Append an audit entry to activity_logs."""
    db.execute(
        "INSERT INTO activity_logs (report_id, actor_name, action, note, created_at) VALUES (?, ?, ?, ?, ?)",
        (report_id, actor_name, action, note, datetime.now().isoformat(timespec="seconds")),
    )
