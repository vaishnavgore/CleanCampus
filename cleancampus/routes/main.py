from datetime import datetime
from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, send_from_directory, url_for

from ..db import get_db
from ..utils import (
    extract_exif_gps,
    generate_ticket_code,
    get_current_user,
    log_activity,
    login_required,
    rate_limit,
    save_uploaded_image,
)

main_bp = Blueprint("main", __name__)


def _parse_float(value):
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _valid_coords(lat, lng) -> bool:
    return lat is not None and lng is not None and (-90.0 <= lat <= 90.0) and (-180.0 <= lng <= 180.0)


@main_bp.route("/sw.js")
def service_worker():
    return send_from_directory(current_app.static_folder, "sw.js", mimetype="application/javascript")


@main_bp.route("/healthz")
def healthz():
    """Lightweight health check endpoint for cloud hosting providers."""
    db = get_db()
    db.execute("SELECT 1").fetchone()
    return jsonify({
        "status": "ok",
        "app": "CleanCampus",
        "version": current_app.config["APP_VERSION"],
        "developer": current_app.config["APP_DEVELOPER"],
    })


@main_bp.route("/")
def index():
    db = get_db()
    stats = db.execute(
        """
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN status IN ('Pending', 'Assigned', 'In Progress') THEN 1 ELSE 0 END) AS open_count,
            SUM(CASE WHEN status = 'Resolved' THEN 1 ELSE 0 END) AS resolved_count,
            SUM(CASE WHEN severity = 'Urgent' AND status != 'Resolved' THEN 1 ELSE 0 END) AS urgent_count
        FROM reports
        """
    ).fetchone()

    total = stats["total"] or 0
    resolved_count = stats["resolved_count"] or 0
    clean_pct = round((resolved_count / total) * 100) if total else 100

    recent_reports = db.execute(
        """
        SELECT r.id, r.ticket_code, r.area, r.category, r.severity, r.status,
               r.description, r.image_path, r.latitude, r.longitude, r.upvotes, r.created_at
        FROM reports r
        ORDER BY r.created_at DESC
        LIMIT 6
        """
    ).fetchall()

    zone_stats = db.execute(
        """
        SELECT area,
               COUNT(*) AS total,
               SUM(CASE WHEN status = 'Resolved' THEN 1 ELSE 0 END) AS resolved,
               SUM(CASE WHEN status IN ('Pending', 'Assigned', 'In Progress') THEN 1 ELSE 0 END) AS open_cnt
        FROM reports
        GROUP BY area
        ORDER BY open_cnt DESC, total DESC
        LIMIT 6
        """
    ).fetchall()

    map_pins = [
        {
            "id": r["id"],
            "ticket_code": r["ticket_code"],
            "area": r["area"],
            "status": r["status"],
            "severity": r["severity"],
            "latitude": r["latitude"],
            "longitude": r["longitude"],
        }
        for r in db.execute(
            """
            SELECT id, ticket_code, area, status, severity, latitude, longitude
            FROM reports
            WHERE latitude IS NOT NULL AND longitude IS NOT NULL
            ORDER BY created_at DESC
            LIMIT 25
            """
        ).fetchall()
    ]

    return render_template(
        "index.html",
        stats=stats,
        clean_pct=clean_pct,
        recent_reports=recent_reports,
        zone_stats=zone_stats,
        map_pins=map_pins,
    )


@main_bp.route("/report", methods=["GET", "POST"])
@rate_limit("submit_report", limit=15, window_seconds=60)
def report():
    user = get_current_user()
    preselected_area = request.args.get("area", "")

    if request.method == "POST":
        reporter_name = (user["name"] if user else request.form.get("name", "")).strip()[:80]
        department = (user["department"] if user and user["department"] else request.form.get("department", "")).strip()[:80]
        area = request.form.get("area", "").strip()
        category = request.form.get("category", "Overflowing Bin").strip()
        severity = request.form.get("severity", "Medium").strip()
        description = request.form.get("description", "").strip()[:1000]

        if not reporter_name or not department or not area or not description:
            flash("Please fill in your name, department, campus area, and description.", "warning")
            return render_template("report.html", preselected_area=area or preselected_area)

        if area not in current_app.config["CAMPUS_AREAS"]:
            flash("Invalid campus area selected.", "danger")
            return render_template("report.html", preselected_area=preselected_area)

        if category not in current_app.config["WASTE_CATEGORIES"]:
            category = "Other"

        if severity not in current_app.config["SEVERITY_LEVELS"]:
            severity = "Medium"

        image = request.files.get("image")
        image_bytes = b""
        filename = ""
        if image and image.filename:
            image_bytes = image.read()
            image.stream.seek(0)
            try:
                filename = save_uploaded_image(image, current_app.config["REPORT_UPLOAD_FOLDER"])
            except ValueError as err:
                flash(str(err), "danger")
                return render_template("report.html", preselected_area=area)

        lat = _parse_float(request.form.get("latitude"))
        lng = _parse_float(request.form.get("longitude"))
        if not _valid_coords(lat, lng):
            lat, lng = None, None
        accuracy = _parse_float(request.form.get("location_accuracy"))
        loc_source = request.form.get("location_source", "manual").strip()
        if loc_source not in ("gps", "exif", "manual"):
            loc_source = "manual"

        # Fallback: extract embedded EXIF GPS from uploaded photo in memory (saved image is EXIF-stripped)
        if (lat is None or lng is None) and image_bytes:
            exif_coords = extract_exif_gps(image_bytes)
            if exif_coords:
                lat, lng = exif_coords
                loc_source = "exif"

        db = get_db()
        now = datetime.now().isoformat(timespec="seconds")
        ticket_code = generate_ticket_code(db)

        cur = db.execute(
            """
            INSERT INTO reports (
                ticket_code, reporter_id, reporter_name, department, area, category,
                severity, description, image_path, latitude, longitude,
                location_accuracy, location_source, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', ?, ?)
            """,
            (
                ticket_code,
                user["id"] if user else None,
                reporter_name,
                department,
                area,
                category,
                severity,
                description,
                filename,
                lat,
                lng,
                accuracy,
                loc_source,
                now,
                now,
            ),
        )
        report_id = cur.lastrowid
        log_activity(db, report_id, reporter_name, "Submitted Report", f"Area: {area} | Category: {category} | Severity: {severity}")

        if user:
            db.execute("UPDATE users SET eco_points = eco_points + 15 WHERE id = ?", (user["id"],))

        db.commit()
        flash(f"Report {ticket_code} submitted! Location & photo saved for the cleanup team.", "success")
        return redirect(url_for("main.report_detail", report_id=report_id))

    return render_template("report.html", preselected_area=preselected_area)


@main_bp.route("/map")
def live_map():
    """Embed sanitized public pin data directly without exposing any public API endpoint."""
    db = get_db()
    rows = db.execute(
        """
        SELECT id, ticket_code, area, category, severity, status, description,
               latitude, longitude, image_path
        FROM reports
        WHERE latitude IS NOT NULL AND longitude IS NOT NULL
        ORDER BY
            CASE status
                WHEN 'Pending' THEN 1
                WHEN 'Assigned' THEN 2
                WHEN 'In Progress' THEN 3
                WHEN 'Resolved' THEN 4
                ELSE 5
            END,
            created_at DESC
        """
    ).fetchall()

    map_reports = [
        {
            "id": r["id"],
            "ticket_code": r["ticket_code"],
            "area": r["area"],
            "category": r["category"],
            "severity": r["severity"],
            "status": r["status"],
            "description": r["description"],
            "latitude": r["latitude"],
            "longitude": r["longitude"],
            "image_url": f"/static/uploads/reports/{r['image_path']}" if r["image_path"] else "",
        }
        for r in rows
    ]
    return render_template("map.html", map_reports=map_reports)


@main_bp.route("/status")
def status():
    db = get_db()
    q = request.args.get("q", "").strip()[:80]
    area = request.args.get("area", "").strip()
    status_filter = request.args.get("status", "").strip()
    severity = request.args.get("severity", "").strip()
    sort = request.args.get("sort", "newest").strip()

    sql = """
        SELECT r.id, r.ticket_code, r.area, r.category, r.severity, r.status,
               r.description, r.image_path, r.latitude, r.longitude, r.location_source,
               r.upvotes, r.created_at, u.name AS assigned_name
        FROM reports r
        LEFT JOIN users u ON r.assigned_to = u.id
        WHERE 1=1
    """
    params = []

    if q:
        sql += " AND (r.ticket_code LIKE ? OR r.description LIKE ? OR r.area LIKE ?)"
        like = f"%{q}%"
        params.extend([like, like, like])
    if area:
        sql += " AND r.area = ?"
        params.append(area)
    if status_filter:
        sql += " AND r.status = ?"
        params.append(status_filter)
    if severity:
        sql += " AND r.severity = ?"
        params.append(severity)

    if sort == "upvotes":
        sql += " ORDER BY r.upvotes DESC, r.created_at DESC"
    elif sort == "severity":
        sql += """
            ORDER BY CASE r.severity
                WHEN 'Urgent' THEN 1
                WHEN 'High' THEN 2
                WHEN 'Medium' THEN 3
                ELSE 4
            END, r.created_at DESC
        """
    else:
        sql += " ORDER BY r.created_at DESC"

    reports = db.execute(sql, params).fetchall()
    return render_template(
        "status.html",
        reports=reports,
        filters={"q": q, "area": area, "status": status_filter, "severity": severity, "sort": sort},
    )


@main_bp.route("/reports/<int:report_id>")
def report_detail(report_id: int):
    db = get_db()
    report = db.execute(
        """
        SELECT r.*, u.name AS assigned_name
        FROM reports r
        LEFT JOIN users u ON r.assigned_to = u.id
        WHERE r.id = ?
        """,
        (report_id,),
    ).fetchone()
    if report is None:
        flash("Report not found.", "warning")
        return redirect(url_for("main.status"))

    logs = db.execute(
        "SELECT * FROM activity_logs WHERE report_id = ? ORDER BY created_at ASC, id ASC",
        (report_id,),
    ).fetchall()
    return render_template("report_detail.html", report=report, logs=logs)


@main_bp.route("/leaderboard")
def leaderboard():
    db = get_db()
    top_students = db.execute(
        """
        SELECT u.id, u.name, u.department, u.eco_points, COUNT(r.id) AS total_reports
        FROM users u
        LEFT JOIN reports r ON r.reporter_id = u.id
        WHERE u.role = 'student'
        GROUP BY u.id
        ORDER BY u.eco_points DESC, total_reports DESC
        LIMIT 10
        """
    ).fetchall()

    top_staff = db.execute(
        """
        SELECT u.id, u.name, u.department, u.eco_points,
               SUM(CASE WHEN r.status = 'Resolved' THEN 1 ELSE 0 END) AS resolved_count
        FROM users u
        LEFT JOIN reports r ON r.assigned_to = u.id
        WHERE u.role = 'staff'
        GROUP BY u.id
        ORDER BY resolved_count DESC, u.eco_points DESC
        """
    ).fetchall()

    area_summary = db.execute(
        """
        SELECT area,
               COUNT(*) AS total,
               SUM(CASE WHEN status = 'Resolved' THEN 1 ELSE 0 END) AS resolved
        FROM reports
        GROUP BY area
        ORDER BY total DESC
        """
    ).fetchall()

    return render_template(
        "leaderboard.html",
        top_students=top_students,
        top_staff=top_staff,
        area_summary=area_summary,
    )


def _eco_tier(points: int):
    tiers = [
        ("Seedling", 0, 50),
        ("Green Scout", 50, 120),
        ("Eco-Guardian", 120, 250),
        ("Campus Champion", 250, 500),
    ]
    for idx, (label, low, high) in enumerate(tiers):
        if points < high or idx == len(tiers) - 1:
            span = max(1, high - low)
            pct = min(100, max(6, round(((points - low) / span) * 100)))
            next_label = tiers[idx + 1][0] if idx + 1 < len(tiers) else "Max Tier"
            pts_to_next = max(0, high - points) if idx + 1 < len(tiers) else 0
            return {
                "label": label,
                "level": idx + 1,
                "pct": pct,
                "next_label": next_label,
                "pts_to_next": pts_to_next,
            }
    return {"label": "Seedling", "level": 1, "pct": 10, "next_label": "Green Scout", "pts_to_next": 50}


@main_bp.route("/profile")
@login_required
def profile():
    user = get_current_user()
    db = get_db()
    submitted = db.execute(
        """
        SELECT id, ticket_code, area, category, severity, status, upvotes, created_at
        FROM reports
        WHERE reporter_id = ?
        ORDER BY created_at DESC
        """,
        (user["id"],),
    ).fetchall()
    assigned = db.execute(
        """
        SELECT id, ticket_code, area, category, severity, status, created_at, resolved_at
        FROM reports
        WHERE assigned_to = ?
        ORDER BY created_at DESC
        """,
        (user["id"],),
    ).fetchall()
    tier = _eco_tier(user["eco_points"] or 0)
    return render_template("profile.html", user=user, tier=tier, submitted=submitted, assigned=assigned)


@main_bp.route("/about")
def about():
    db = get_db()
    summary = db.execute(
        """
        SELECT COUNT(*) AS total_reports,
               SUM(CASE WHEN status = 'Resolved' THEN 1 ELSE 0 END) AS resolved_reports,
               (SELECT COUNT(*) FROM users) AS total_users
        FROM reports
        """
    ).fetchone()
    return render_template("about.html", summary=summary)
