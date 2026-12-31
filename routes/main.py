"""Dashboard, scanning history and settings."""
from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from database import db
from models import (AdminUser, AnswerSheet, Department, Examination, ScanHistory, Student, StudentResult,
                    Subject)
from routes.auth import admin_required

bp = Blueprint("main", __name__)


@bp.route("/")
@admin_required
def dashboard():
    count = lambda model, *where: db.session.query(func.count(model.id)).filter(*where).scalar()
    ok = ("extracted", "approved")
    stats = [("Total Students", count(Student), "bi-people"),
             ("Examinations", count(Examination), "bi-journal-text"),
             ("Answer Sheets", count(AnswerSheet), "bi-files"),
             ("Scanned Successfully", count(AnswerSheet, AnswerSheet.status.in_(ok)), "bi-check2-circle"),
             ("Pending Verification", count(AnswerSheet, AnswerSheet.status == "extracted")
              + count(StudentResult, StudentResult.status == "verified"), "bi-hourglass-split"),
             ("Published Results", count(StudentResult, StudentResult.status == "published"), "bi-megaphone")]
    final = StudentResult.status.in_(("approved", "published"))
    by_exam = db.session.query(Examination, func.avg(StudentResult.percentage)).join(
        StudentResult).filter(final).group_by(Examination.id).order_by(Examination.exam_date.desc()).limit(8).all()
    by_subject = db.session.query(Subject.code, func.avg(StudentResult.percentage)).join(
        Examination, Examination.subject_id == Subject.id).join(StudentResult).filter(final).group_by(
        Subject.code).all()
    bands = [("Below 50%", 0, 50), ("50 to 64%", 50, 65), ("65 to 79%", 65, 80), ("80% and above", 80, 101)]
    charts = {
        "exam": {"labels": [f"{e.subject.code} {e.cat_type}" for e, _ in by_exam],
                 "values": [round(float(v), 2) for _, v in by_exam]},
        "subject": {"labels": [c for c, _ in by_subject], "values": [round(float(v), 2) for _, v in by_subject]},
        "bands": {"labels": [b[0] for b in bands],
                  "values": [count(StudentResult, final, StudentResult.percentage >= lo,
                                   StudentResult.percentage < hi) for _, lo, hi in bands]},
        "scans": {"labels": ["Succeeded", "Failed", "Rejected"],
                  "values": [count(AnswerSheet, AnswerSheet.status.in_(ok)),
                             count(AnswerSheet, AnswerSheet.status == "failed"),
                             count(AnswerSheet, AnswerSheet.status == "rejected")]},
    }
    return render_template(
        "dashboard.html", stats=stats, charts=charts,
        activity=ScanHistory.query.order_by(ScanHistory.id.desc()).limit(8).all(),
        sheets=AnswerSheet.query.order_by(AnswerSheet.id.desc()).limit(6).all())


@bp.route("/history")
@admin_required
def history():
    q = request.args.get("q", "").strip()
    query = ScanHistory.query
    if q:
        query = query.filter(db.or_(ScanHistory.register_number.contains(q, autoescape=True),
                                    ScanHistory.file_name.contains(q, autoescape=True),
                                    ScanHistory.exam_name.contains(q, autoescape=True)))
    page = query.order_by(ScanHistory.id.desc()).paginate(page=request.args.get("page", 1, type=int),
                                                          per_page=25, error_out=False)
    pending = AnswerSheet.query.filter(AnswerSheet.status.in_(("uploaded", "failed", "rejected", "extracted"))
                                       ).order_by(AnswerSheet.id.desc()).limit(50).all()
    return render_template("history.html", page=page, q=q, pending=pending)


@bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    if request.method == "POST":
        form, action = request.form, request.form.get("action")
        if action == "password":
            if not current_user.check_password(form.get("current", "")):
                flash("The current password is wrong.", "danger")
            elif len(form.get("new", "")) < 8 or form.get("new") != form.get("repeat"):
                flash("The new password needs 8+ characters and both entries must match.", "danger")
            else:
                current_user.set_password(form["new"])
                db.session.commit()
                flash("Password changed.", "success")
        elif action == "admin":
            username, password = form.get("username", "").strip()[:50], form.get("password", "")
            if not username or len(password) < 8 or AdminUser.query.filter_by(username=username).first():
                flash("Use a new username and a password of 8+ characters.", "danger")
            else:
                user = AdminUser(username=username, full_name=form.get("full_name", "").strip()[:100] or username)
                user.set_password(password)
                db.session.add(user)
                db.session.commit()
                flash("Administrator added.", "success")
        elif action == "department":
            code, name = form.get("code", "").strip().upper()[:20], form.get("name", "").strip()[:120]
            if not code or not name or Department.query.filter_by(code=code).first():
                flash("Enter a new department code and a name.", "danger")
            else:
                db.session.add(Department(code=code, name=name))
                db.session.commit()
                flash("Department added.", "success")
        return redirect(url_for("main.settings"))
    return render_template("settings.html", departments=Department.query.order_by(Department.code).all(),
                           admins=AdminUser.query.order_by(AdminUser.username).all(),
                           model=current_app.config["GEMINI_MODEL"],
                           mode=current_app.config["AI_MODE"],
                           has_key=bool(current_app.config["GEMINI_API_KEY"]))
