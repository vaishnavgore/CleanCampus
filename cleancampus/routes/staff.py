from datetime import datetime
from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from ..db import get_db
from ..utils import get_current_user, haversine_meters, log_activity, role_required, save_uploaded_image

staff_bp = Blueprint("staff", __name__, url_prefix="/staff")


@staff_bp.route("/")
@role_required("staff", "admin")
def dashboard():
    user = get_current_user()
    db = get_db()
    scope = request.args.get("scope", "open")
    user_lat = request.args.get("lat", type=float)
    user_lng = request.args.get("lng", type=float)

    where = "WHERE r.status IN ('Pending', 'Assigned', 'In Progress')" if scope == "open" else ""
    rows = db.execute(
        f"""
        SELECT r.*, u.name AS assigned_name
        FROM reports r
        LEFT JOIN users u ON r.assigned_to = u.id
        {where}
        ORDER BY
            CASE WHEN r.assigned_to = ? THEN 0 ELSE 1 END,
            CASE r.severity WHEN 'Urgent' THEN 1 WHEN 'High' THEN 2 WHEN 'Medium' THEN 3 ELSE 4 END,
            r.created_at DESC
        """,
        (user["id"],),
    ).fetchall()

    tasks = []
    for row in rows:
        item = dict(row)
        if user_lat is not None and user_lng is not None and item["latitude"] is not None and item["longitude"] is not None:
            dist = haversine_meters(user_lat, user_lng, item["latitude"], item["longitude"])
            item["distance_m"] = round(dist)
            item["walk_min"] = max(1, round(dist / 75.0))
        else:
            item["distance_m"] = None
            item["walk_min"] = None
        tasks.append(item)

    if user_lat is not None and user_lng is not None:
        tasks.sort(key=lambda t: (t["distance_m"] is None, t["distance_m"] or 0))

    return render_template(
        "staff/dashboard.html",
        tasks=tasks,
        scope=scope,
        user_lat=user_lat,
        user_lng=user_lng,
    )


@staff_bp.route("/update/<int:report_id>", methods=["POST"])
@role_required("staff", "admin")
def update_task(report_id: int):
    user = get_current_user()
    new_status = request.form.get("status", "").strip()
    note = request.form.get("note", "").strip()[:300]

    if new_status not in ("Assigned", "In Progress", "Resolved"):
        flash("Invalid status transition.", "danger")
        return redirect(url_for("staff.dashboard"))

    db = get_db()
    report = db.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    if report is None:
        flash("Report not found.", "warning")
        return redirect(url_for("staff.dashboard"))

    resolved_filename = report["resolved_image_path"]
    proof_file = request.files.get("resolved_image")
    if proof_file and proof_file.filename:
        try:
            resolved_filename = save_uploaded_image(proof_file, current_app.config["RESOLVED_UPLOAD_FOLDER"])
        except ValueError as err:
            flash(str(err), "danger")
            return redirect(url_for("staff.dashboard"))

    now = datetime.now().isoformat(timespec="seconds")
    resolved_at = now if new_status == "Resolved" else report["resolved_at"]
    assigned_to = report["assigned_to"] or user["id"]

    db.execute(
        """
        UPDATE reports
        SET status = ?, assigned_to = ?, resolved_image_path = ?, updated_at = ?, resolved_at = ?
        WHERE id = ?
        """,
        (new_status, assigned_to, resolved_filename, now, resolved_at, report_id),
    )

    if new_status == "Resolved" and report["status"] != "Resolved":
        db.execute("UPDATE users SET eco_points = eco_points + 25 WHERE id = ?", (assigned_to,))

    log_activity(db, report_id, user["name"], f"Marked {new_status}", note or f"Updated by {user['role']}")
    db.commit()

    flash(f"Ticket {report['ticket_code']} updated to {new_status}.", "success")
    return redirect(url_for("staff.dashboard"))
