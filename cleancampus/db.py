import os
import sqlite3
from datetime import datetime, timedelta
from flask import current_app, g
from werkzeug.security import generate_password_hash


def get_db() -> sqlite3.Connection:
    """Return a per-request SQLite connection with row factory enabled."""
    if "db" not in g:
        db_path = current_app.config["DATABASE_PATH"]
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        conn = sqlite3.connect(db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        g.db = conn
    return g.db


def close_db(_exc=None) -> None:
    """Close the per-request database connection if open."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(seed_demo: bool = True) -> None:
    """Create database tables and optionally seed demo accounts and sample reports."""
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('student', 'staff', 'admin')),
            department TEXT DEFAULT '',
            eco_points INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_code TEXT NOT NULL UNIQUE,
            reporter_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            reporter_name TEXT NOT NULL,
            department TEXT NOT NULL,
            area TEXT NOT NULL,
            category TEXT NOT NULL,
            severity TEXT NOT NULL CHECK(severity IN ('Low', 'Medium', 'High', 'Urgent')),
            description TEXT NOT NULL,
            image_path TEXT DEFAULT '',
            resolved_image_path TEXT DEFAULT '',
            latitude REAL,
            longitude REAL,
            location_accuracy REAL,
            location_source TEXT DEFAULT 'manual',
            status TEXT NOT NULL CHECK(status IN ('Pending', 'Assigned', 'In Progress', 'Resolved', 'Rejected')),
            assigned_to INTEGER REFERENCES users(id) ON DELETE SET NULL,
            upvotes INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            resolved_at TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS report_upvotes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
            voter_key TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(report_id, voter_key)
        );

        CREATE TABLE IF NOT EXISTS activity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
            actor_name TEXT NOT NULL,
            action TEXT NOT NULL,
            note TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS campus_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            campus_name TEXT NOT NULL,
            campus_address TEXT DEFAULT '',
            campus_lat REAL NOT NULL,
            campus_lng REAL NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    existing_campus = db.execute("SELECT COUNT(*) FROM campus_settings WHERE id = 1").fetchone()[0]
    if existing_campus == 0:
        db.execute(
            """
            INSERT INTO campus_settings (id, campus_name, campus_address, campus_lat, campus_lng, updated_at)
            VALUES (1, ?, ?, ?, ?, ?)
            """,
            (
                current_app.config["CAMPUS_NAME"],
                current_app.config.get("CAMPUS_ADDRESS", ""),
                float(current_app.config["CAMPUS_LAT"]),
                float(current_app.config["CAMPUS_LNG"]),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
    db.commit()

    if seed_demo:
        _seed_initial_data(db)


def get_campus_settings() -> dict:
    """Return active campus name, address, and GPS coordinates from DB with config fallback."""
    fallback = {
        "campus_name": current_app.config["CAMPUS_NAME"],
        "campus_address": current_app.config.get("CAMPUS_ADDRESS", ""),
        "campus_lat": float(current_app.config["CAMPUS_LAT"]),
        "campus_lng": float(current_app.config["CAMPUS_LNG"]),
    }
    try:
        row = get_db().execute(
            "SELECT campus_name, campus_address, campus_lat, campus_lng FROM campus_settings WHERE id = 1"
        ).fetchone()
        if row:
            return {
                "campus_name": row["campus_name"],
                "campus_address": row["campus_address"] or "",
                "campus_lat": float(row["campus_lat"]),
                "campus_lng": float(row["campus_lng"]),
            }
    except sqlite3.Error:
        pass
    return fallback


def _seed_initial_data(db: sqlite3.Connection) -> None:
    """Insert demo users and realistic campus sample reports if database is empty."""
    existing_users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if existing_users > 0:
        return

    now = datetime.now()
    demo_users = [
        ("Campus Admin", "admin@cleancampus.edu", "admin123", "admin", "Administration", 0),
        ("Ramesh Patil (Cleaner)", "staff@cleancampus.edu", "staff123", "staff", "Housekeeping", 120),
        ("Suresh Shinde (Cleaner)", "cleaner2@cleancampus.edu", "staff123", "staff", "Maintenance", 95),
        ("Vaishnav Gore", "student@cleancampus.edu", "student123", "student", "Computer / AI-ML", 85),
        ("Priya Kulkarni", "priya@cleancampus.edu", "student123", "student", "Mechanical", 65),
        ("Aarav Deshmukh", "aarav@cleancampus.edu", "student123", "student", "Civil", 45),
    ]
    for name, email, pwd, role, dept, pts in demo_users:
        db.execute(
            """
            INSERT INTO users (name, email, password_hash, role, department, eco_points, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (name, email, generate_password_hash(pwd), role, dept, pts, now.isoformat(timespec="seconds")),
        )
    db.commit()

    admin_id = db.execute("SELECT id FROM users WHERE email='admin@cleancampus.edu'").fetchone()["id"]
    staff1_id = db.execute("SELECT id FROM users WHERE email='staff@cleancampus.edu'").fetchone()["id"]
    staff2_id = db.execute("SELECT id FROM users WHERE email='cleaner2@cleancampus.edu'").fetchone()["id"]
    student_id = db.execute("SELECT id FROM users WHERE email='student@cleancampus.edu'").fetchone()["id"]
    priya_id = db.execute("SELECT id FROM users WHERE email='priya@cleancampus.edu'").fetchone()["id"]

    sample_reports = [
        (
            "CC-2026-0001",
            student_id,
            "Vaishnav Gore",
            "Computer / AI-ML",
            "Canteen",
            "Overflowing Bin",
            "Urgent",
            "Main canteen dustbin near seating area is overflowing after lunch break and attracting flies.",
            19.1185,
            74.1749,
            8.0,
            "gps",
            "Pending",
            None,
            7,
            now - timedelta(hours=3),
            now - timedelta(hours=3),
            "",
        ),
        (
            "CC-2026-0002",
            priya_id,
            "Priya Kulkarni",
            "Mechanical",
            "Hostel",
            "Litter / Plastic",
            "High",
            "Plastic bottles and snack wrappers scattered behind Boys Hostel B-Wing staircase.",
            19.1176,
            74.1736,
            12.0,
            "gps",
            "Assigned",
            staff1_id,
            4,
            now - timedelta(hours=6),
            now - timedelta(hours=4),
            "",
        ),
        (
            "CC-2026-0003",
            student_id,
            "Vaishnav Gore",
            "Computer / AI-ML",
            "Parking",
            "Drainage / Waterlogging",
            "High",
            "Clogged storm drain near two-wheeler parking shed causing stagnant dirty water.",
            19.1189,
            74.1739,
            10.0,
            "exif",
            "In Progress",
            staff2_id,
            5,
            now - timedelta(days=1, hours=2),
            now - timedelta(hours=2),
            "",
        ),
        (
            "CC-2026-0004",
            priya_id,
            "Priya Kulkarni",
            "Mechanical",
            "Campus Gate",
            "Damaged Bin",
            "Medium",
            "Green dry-waste bin lid is broken near the main security gate.",
            19.1192,
            74.1752,
            15.0,
            "manual",
            "Resolved",
            staff1_id,
            3,
            now - timedelta(days=2),
            now - timedelta(days=1),
            (now - timedelta(days=1)).isoformat(timespec="seconds"),
        ),
        (
            "CC-2026-0005",
            student_id,
            "Vaishnav Gore",
            "Computer / AI-ML",
            "Academic Block",
            "Hazardous / E-Waste",
            "Medium",
            "Old burnt fluorescent tubes and broken lab cables stacked outside Electronics Lab.",
            19.1179,
            74.1741,
            9.0,
            "gps",
            "Resolved",
            staff2_id,
            6,
            now - timedelta(days=3),
            now - timedelta(days=2, hours=18),
            (now - timedelta(days=2, hours=18)).isoformat(timespec="seconds"),
        ),
    ]

    for row in sample_reports:
        (
            code,
            rep_id,
            rep_name,
            dept,
            area,
            cat,
            sev,
            desc,
            lat,
            lng,
            acc,
            loc_src,
            status,
            assigned,
            upvotes,
            created,
            updated,
            resolved,
        ) = row
        cur = db.execute(
            """
            INSERT INTO reports (
                ticket_code, reporter_id, reporter_name, department, area, category,
                severity, description, latitude, longitude, location_accuracy,
                location_source, status, assigned_to, upvotes, created_at, updated_at, resolved_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                code,
                rep_id,
                rep_name,
                dept,
                area,
                cat,
                sev,
                desc,
                lat,
                lng,
                acc,
                loc_src,
                status,
                assigned,
                upvotes,
                created.isoformat(timespec="seconds"),
                updated.isoformat(timespec="seconds"),
                resolved,
            ),
        )
        rid = cur.lastrowid
        db.execute(
            "INSERT INTO activity_logs (report_id, actor_name, action, note, created_at) VALUES (?, ?, ?, ?, ?)",
            (rid, rep_name, "Submitted Report", f"Reported in {area} ({sev} severity)", created.isoformat(timespec="seconds")),
        )
        if status in ("Assigned", "In Progress", "Resolved"):
            db.execute(
                "INSERT INTO activity_logs (report_id, actor_name, action, note, created_at) VALUES (?, ?, ?, ?, ?)",
                (rid, "Campus Admin", "Assigned Task", "Dispatched to campus cleaning crew", updated.isoformat(timespec="seconds")),
            )
        if status == "Resolved":
            db.execute(
                "INSERT INTO activity_logs (report_id, actor_name, action, note, created_at) VALUES (?, ?, ?, ?, ?)",
                (rid, "Housekeeping", "Resolved Issue", "Area cleaned and verified", resolved),
            )
    db.commit()
