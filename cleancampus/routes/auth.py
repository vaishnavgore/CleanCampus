from datetime import datetime
import re
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from ..db import get_db
from ..utils import get_csrf_token, get_current_user, login_required, rate_limit

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def _strong_password(pwd: str) -> bool:
    return len(pwd) >= 8 and bool(re.search(r"[A-Za-z]", pwd)) and bool(re.search(r"\d", pwd))


@auth_bp.route("/login", methods=["GET", "POST"])
@rate_limit("auth_login", limit=10, window_seconds=60)
def login():
    if get_current_user() is not None:
        return redirect(url_for("main.index"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE lower(email) = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session.permanent = True
            session["user_id"] = user["id"]
            get_csrf_token()
            flash(f"Welcome back, {user['name']}!", "success")
            if user["role"] == "admin":
                return redirect(url_for("admin.dashboard"))
            if user["role"] == "staff":
                return redirect(url_for("staff.dashboard"))
            return redirect(url_for("main.index"))
        flash("Invalid email or password.", "danger")

    return render_template("auth/login.html")


@auth_bp.route("/register", methods=["GET", "POST"])
@rate_limit("auth_register", limit=6, window_seconds=60)
def register():
    if get_current_user() is not None:
        return redirect(url_for("main.index"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()[:80]
        email = request.form.get("email", "").strip().lower()[:120]
        department = request.form.get("department", "").strip()[:80]
        password = request.form.get("password", "")

        if not name or "@" not in email or not _strong_password(password):
            flash("Enter your name, valid email, and a password (min 8 chars with letters & numbers).", "warning")
            return render_template("auth/register.html")

        db = get_db()
        exists = db.execute("SELECT id FROM users WHERE lower(email) = ?", (email,)).fetchone()
        if exists:
            flash("An account with this email already exists.", "warning")
            return render_template("auth/register.html")

        cur = db.execute(
            """
            INSERT INTO users (name, email, password_hash, role, department, eco_points, created_at)
            VALUES (?, ?, ?, 'student', ?, 10, ?)
            """,
            (name, email, generate_password_hash(password), department or "General", datetime.now().isoformat(timespec="seconds")),
        )
        db.commit()
        session.clear()
        session.permanent = True
        session["user_id"] = cur.lastrowid
        get_csrf_token()
        flash("Account created! You earned 10 welcome Eco-Points.", "success")
        return redirect(url_for("main.index"))

    return render_template("auth/register.html")


@auth_bp.route("/password", methods=["GET", "POST"])
@login_required
@rate_limit("auth_password", limit=8, window_seconds=60)
def change_password():
    user = get_current_user()
    if request.method == "POST":
        current_pwd = request.form.get("current_password", "")
        new_pwd = request.form.get("new_password", "")
        confirm_pwd = request.form.get("confirm_password", "")

        if not check_password_hash(user["password_hash"], current_pwd):
            flash("Current password is incorrect.", "danger")
            return render_template("auth/password.html")
        if new_pwd != confirm_pwd:
            flash("New passwords do not match.", "warning")
            return render_template("auth/password.html")
        if not _strong_password(new_pwd):
            flash("New password must be at least 8 characters and include letters and numbers.", "warning")
            return render_template("auth/password.html")

        db = get_db()
        db.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (generate_password_hash(new_pwd), user["id"]),
        )
        db.commit()
        session.clear()
        session.permanent = True
        session["user_id"] = user["id"]
        get_csrf_token()
        flash("Password updated successfully.", "success")
        return redirect(url_for("main.index"))

    return render_template("auth/password.html")


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("main.index"))
