from functools import wraps

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from models import AdminUser
from security import clear_failures, record_failure, too_many_attempts

bp = Blueprint("auth", __name__)


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.role != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()[:50]
        key = f"admin:{request.remote_addr}:{username.lower()}"
        if too_many_attempts(key):
            flash("Too many failed attempts. Try again in 15 minutes.", "danger")
        else:
            user = AdminUser.query.filter_by(username=username).first()
            if user and user.check_password(request.form.get("password", "")):
                clear_failures(key)
                session.clear()
                session.permanent = True
                login_user(user)
                return redirect(url_for("main.dashboard"))
            record_failure(key)
            flash("Wrong username or password.", "danger")
    return render_template("login.html")


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    session.clear()
    return redirect(url_for("auth.login"))
