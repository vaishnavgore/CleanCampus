from datetime import datetime
from flask import Blueprint, jsonify, request

from ..db import get_db
from ..utils import api_auth_required, extract_exif_gps, get_current_user, haversine_meters, rate_limit

api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.route("/reports", methods=["GET"])
@api_auth_required("staff", "admin")
@rate_limit("api_reports", limit=60, window_seconds=60)
def list_reports():
    """Staff/Admin-only report list; unauthenticated callers receive 404."""
    db = get_db()
    status_filter = request.args.get("status", "").strip()
    area = request.args.get("area", "").strip()
    user_lat = request.args.get("lat", type=float)
    user_lng = request.args.get("lng", type=float)

    sql = """
        SELECT r.*, u.name AS assigned_name
        FROM reports r
        LEFT JOIN users u ON r.assigned_to = u.id
        WHERE 1=1
    """
    params = []
    if status_filter:
        sql += " AND r.status = ?"
        params.append(status_filter)
    if area:
        sql += " AND r.area = ?"
        params.append(area)
    sql += " ORDER BY r.created_at DESC"

    rows = db.execute(sql, params).fetchall()
    items = []
    for r in rows:
        d = {
            "id": r["id"],
            "ticket_code": r["ticket_code"],
            "area": r["area"],
            "category": r["category"],
            "severity": r["severity"],
            "description": r["description"],
            "status": r["status"],
            "assigned_name": r["assigned_name"],
            "upvotes": r["upvotes"],
            "latitude": r["latitude"],
            "longitude": r["longitude"],
            "location_source": r["location_source"],
            "image_url": f"/static/uploads/reports/{r['image_path']}" if r["image_path"] else "",
            "resolved_image_url": f"/static/uploads/resolved/{r['resolved_image_path']}" if r["resolved_image_path"] else "",
            "created_at": r["created_at"],
            "resolved_at": r["resolved_at"],
        }
        if user_lat is not None and user_lng is not None and r["latitude"] is not None and r["longitude"] is not None:
            dist = haversine_meters(user_lat, user_lng, r["latitude"], r["longitude"])
            d["distance_m"] = round(dist)
            d["walk_min"] = max(1, round(dist / 75.0))
        items.append(d)

    if user_lat is not None and user_lng is not None:
        items.sort(key=lambda x: (x.get("distance_m") is None, x.get("distance_m") or 0))

    return jsonify({"count": len(items), "reports": items})


@api_bp.route("/stats", methods=["GET"])
@api_auth_required("admin")
@rate_limit("api_stats", limit=60, window_seconds=60)
def stats():
    """Admin-only stats API; hidden (404) from everyone else."""
    db = get_db()
    row = db.execute(
        """
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN status = 'Pending' THEN 1 ELSE 0 END) AS pending,
            SUM(CASE WHEN status IN ('Assigned', 'In Progress') THEN 1 ELSE 0 END) AS active,
            SUM(CASE WHEN status = 'Resolved' THEN 1 ELSE 0 END) AS resolved
        FROM reports
        """
    ).fetchone()
    return jsonify(dict(row))


@api_bp.route("/reports/<int:report_id>/upvote", methods=["POST"])
@api_auth_required()
@rate_limit("api_upvote", limit=30, window_seconds=60)
def upvote_report(report_id: int):
    """Authenticated & CSRF-protected report confirmation upvote."""
    db = get_db()
    report = db.execute("SELECT id, upvotes FROM reports WHERE id = ?", (report_id,)).fetchone()
    if report is None:
        return jsonify({"error": "Report not found"}), 404

    user = get_current_user()
    voter_key = f"user:{user['id']}"

    existing = db.execute(
        "SELECT id FROM report_upvotes WHERE report_id = ? AND voter_key = ?",
        (report_id, voter_key),
    ).fetchone()

    if existing:
        return jsonify({"upvotes": report["upvotes"], "already_voted": True})

    db.execute(
        "INSERT INTO report_upvotes (report_id, voter_key, created_at) VALUES (?, ?, ?)",
        (report_id, voter_key, datetime.now().isoformat(timespec="seconds")),
    )
    db.execute("UPDATE reports SET upvotes = upvotes + 1 WHERE id = ?", (report_id,))
    db.commit()

    updated = db.execute("SELECT upvotes FROM reports WHERE id = ?", (report_id,)).fetchone()
    return jsonify({"upvotes": updated["upvotes"], "already_voted": False})


@api_bp.route("/exif-gps", methods=["POST"])
@api_auth_required()
@rate_limit("api_exif", limit=25, window_seconds=60)
def exif_gps():
    """Authenticated & CSRF-protected EXIF GPS extraction helper."""
    file = request.files.get("image")
    if not file or not file.filename:
        return jsonify({"found": False, "error": "No image provided"}), 400

    coords = extract_exif_gps(file.read())
    if not coords:
        return jsonify({"found": False})

    return jsonify({"found": True, "latitude": coords[0], "longitude": coords[1]})
