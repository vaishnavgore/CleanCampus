import csv
from datetime import datetime
from io import StringIO
import re
from flask import Blueprint, Response, current_app, flash, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

from ..db import get_db
from ..utils import get_current_user, log_activity, rate_limit, role_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/")
@role_required("admin")
def dashboard():
    db = get_db()
    reports = db.execute(
        """
        SELECT r.*, u.name AS assigned_name
        FROM reports r
        LEFT JOIN users u ON r.assigned_to = u.id
        ORDER BY
            CASE r.status WHEN 'Pending' THEN 1 WHEN 'Assigned' THEN 2 WHEN 'In Progress' THEN 3 WHEN 'Resolved' THEN 4 ELSE 5 END,
            r.created_at DESC
        """
    ).fetchall()

    staff_members = db.execute(
        "SELECT id, name, email, role, department, created_at FROM users WHERE role IN ('staff', 'admin') ORDER BY role ASC, name ASC"
    ).fetchall()

    summary = db.execute(
        """
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN status = 'Pending' THEN 1 ELSE 0 END) AS pending,
            SUM(CASE WHEN status IN ('Assigned', 'In Progress') THEN 1 ELSE 0 END) AS active,
            SUM(CASE WHEN status = 'Resolved' THEN 1 ELSE 0 END) AS resolved,
            SUM(CASE WHEN severity = 'Urgent' AND status != 'Resolved' THEN 1 ELSE 0 END) AS urgent
        FROM reports
        """
    ).fetchone()

    area_rows = db.execute(
        "SELECT area, COUNT(*) AS cnt FROM reports GROUP BY area ORDER BY cnt DESC"
    ).fetchall()
    cat_rows = db.execute(
        "SELECT category, COUNT(*) AS cnt FROM reports GROUP BY category ORDER BY cnt DESC"
    ).fetchall()
    status_rows = db.execute(
        "SELECT status, COUNT(*) AS cnt FROM reports GROUP BY status"
    ).fetchall()

    # Average resolution time in hours for resolved tickets
    resolved_rows = db.execute(
        "SELECT created_at, resolved_at FROM reports WHERE status = 'Resolved' AND resolved_at != ''"
    ).fetchall()
    durations = []
    for rr in resolved_rows:
        try:
            d = (datetime.fromisoformat(rr["resolved_at"]) - datetime.fromisoformat(rr["created_at"])).total_seconds() / 3600.0
            if d >= 0:
                durations.append(d)
        except ValueError:
            pass
    avg_hours = round(sum(durations) / len(durations), 1) if durations else 0.0

    chart_data = {
        "areas": {"labels": [r["area"] for r in area_rows], "values": [r["cnt"] for r in area_rows]},
        "categories": {"labels": [r["category"] for r in cat_rows], "values": [r["cnt"] for r in cat_rows]},
        "statuses": {"labels": [r["status"] for r in status_rows], "values": [r["cnt"] for r in status_rows]},
    }

    return render_template(
        "admin/dashboard.html",
        reports=reports,
        staff_members=staff_members,
        summary=summary,
        avg_hours=avg_hours,
        chart_data=chart_data,
    )


@admin_bp.route("/assign/<int:report_id>", methods=["POST"])
@role_required("admin")
def assign_report(report_id: int):
    user = get_current_user()
    db = get_db()
    report = db.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    if report is None:
        flash("Report not found.", "warning")
        return redirect(url_for("admin.dashboard"))

    status = request.form.get("status", report["status"]).strip()
    severity = request.form.get("severity", report["severity"]).strip()
    assigned_to_raw = request.form.get("assigned_to", "").strip()
    assigned_to = int(assigned_to_raw) if assigned_to_raw.isdigit() else None

    if status not in current_app.config["STATUS_LEVELS"]:
        status = report["status"]
    if severity not in current_app.config["SEVERITY_LEVELS"]:
        severity = report["severity"]

    if assigned_to and status == "Pending":
        status = "Assigned"

    now = datetime.now().isoformat(timespec="seconds")
    resolved_at = now if status == "Resolved" else ("" if status != "Resolved" else report["resolved_at"])

    db.execute(
        """
        UPDATE reports
        SET status = ?, severity = ?, assigned_to = ?, updated_at = ?, resolved_at = ?
        WHERE id = ?
        """,
        (status, severity, assigned_to, now, resolved_at, report_id),
    )

    staff_name = "Unassigned"
    if assigned_to:
        row = db.execute("SELECT name FROM users WHERE id = ?", (assigned_to,)).fetchone()
        if row:
            staff_name = row["name"]

    log_activity(
        db,
        report_id,
        user["name"],
        f"Admin Updated ({status})",
        f"Priority: {severity} | Assigned to: {staff_name}",
    )
    db.commit()
    flash(f"Updated {report['ticket_code']} ({status}, assigned to {staff_name}).", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/delete/<int:report_id>", methods=["POST"])
@role_required("admin")
def delete_report(report_id: int):
    db = get_db()
    report = db.execute("SELECT ticket_code FROM reports WHERE id = ?", (report_id,)).fetchone()
    if report:
        db.execute("DELETE FROM reports WHERE id = ?", (report_id,))
        db.commit()
        flash(f"Deleted report {report['ticket_code']}.", "info")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/export.csv")
@role_required("admin")
def export_csv():
    db = get_db()
    rows = db.execute(
        """
        SELECT r.ticket_code, r.reporter_name, r.department, r.area, r.category,
               r.severity, r.status, u.name AS assigned_staff, r.upvotes,
               r.latitude, r.longitude, r.created_at, r.resolved_at, r.description
        FROM reports r
        LEFT JOIN users u ON r.assigned_to = u.id
        ORDER BY r.created_at DESC
        """
    ).fetchall()

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Ticket Code", "Reporter", "Department", "Area", "Category",
        "Severity", "Status", "Assigned Staff", "Upvotes",
        "Latitude", "Longitude", "Created At", "Resolved At", "Description",
    ])
    for r in rows:
        writer.writerow([
            r["ticket_code"], r["reporter_name"], r["department"], r["area"],
            r["category"], r["severity"], r["status"], r["assigned_staff"] or "",
            r["upvotes"], r["latitude"] or "", r["longitude"] or "",
            r["created_at"], r["resolved_at"] or "", r["description"],
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=cleancampus_reports.csv"},
    )


@admin_bp.route("/users/create", methods=["POST"])
@role_required("admin")
@rate_limit("admin_create_user", limit=15, window_seconds=60)
def create_team_user():
    name = request.form.get("name", "").strip()[:80]
    email = request.form.get("email", "").strip().lower()[:120]
    department = request.form.get("department", "").strip()[:80] or "Housekeeping"
    role = request.form.get("role", "staff").strip()
    password = request.form.get("password", "")

    if role not in ("staff", "admin"):
        flash("Role must be Cleaning Staff or Admin.", "danger")
        return redirect(url_for("admin.dashboard"))

    strong = len(password) >= 8 and bool(re.search(r"[A-Za-z]", password)) and bool(re.search(r"\d", password))
    if not name or "@" not in email or not strong:
        flash("Provide name, valid email, and password (min 8 chars with letters & numbers).", "warning")
        return redirect(url_for("admin.dashboard"))

    db = get_db()
    if db.execute("SELECT id FROM users WHERE lower(email) = ?", (email,)).fetchone():
        flash("An account with this email already exists.", "warning")
        return redirect(url_for("admin.dashboard"))

    db.execute(
        """
        INSERT INTO users (name, email, password_hash, role, department, eco_points, created_at)
        VALUES (?, ?, ?, ?, ?, 0, ?)
        """,
        (name, email, generate_password_hash(password), role, department, datetime.now().isoformat(timespec="seconds")),
    )
    db.commit()
    flash(f"Created {role} account for {name} ({email}).", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/users/<int:user_id>/delete", methods=["POST"])
@role_required("admin")
def delete_team_user(user_id: int):
    me = get_current_user()
    if me["id"] == user_id:
        flash("You cannot delete your own active admin account.", "warning")
        return redirect(url_for("admin.dashboard"))

    db = get_db()
    target = db.execute("SELECT name, role FROM users WHERE id = ?", (user_id,)).fetchone()
    if target and target["role"] in ("staff", "admin"):
        db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        db.commit()
        flash(f"Removed team account: {target['name']}.", "info")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/campus", methods=["POST"])
@role_required("admin")
def update_campus_location():
    campus_name = request.form.get("campus_name", "").strip()[:120]
    campus_address = request.form.get("campus_address", "").strip()[:220]
    try:
        campus_lat = float(request.form.get("campus_lat", ""))
        campus_lng = float(request.form.get("campus_lng", ""))
    except (TypeError, ValueError):
        flash("Enter valid numeric latitude and longitude coordinates.", "danger")
        return redirect(url_for("admin.dashboard"))

    if not campus_name or not (-90.0 <= campus_lat <= 90.0) or not (-180.0 <= campus_lng <= 180.0):
        flash("Provide a college name and valid GPS coordinates.", "warning")
        return redirect(url_for("admin.dashboard"))

    db = get_db()
    db.execute(
        """
        INSERT INTO campus_settings (id, campus_name, campus_address, campus_lat, campus_lng, updated_at)
        VALUES (1, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            campus_name = excluded.campus_name,
            campus_address = excluded.campus_address,
            campus_lat = excluded.campus_lat,
            campus_lng = excluded.campus_lng,
            updated_at = excluded.updated_at
        """,
        (campus_name, campus_address, round(campus_lat, 6), round(campus_lng, 6), datetime.now().isoformat(timespec="seconds")),
    )
    db.commit()
    flash(f"College location updated: {campus_name} ({campus_lat:.5f}, {campus_lng:.5f}).", "success")
    return redirect(url_for("admin.dashboard"))
