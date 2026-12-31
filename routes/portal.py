"""Student result portal: register or roll number plus an institution-issued access code."""
import time

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database import db
from models import QuestionMark, Student, StudentResult
from security import clear_failures, record_failure, too_many_attempts

bp = Blueprint("portal", __name__, url_prefix="/portal")
SESSION_SECONDS = 10 * 60
_DUMMY = generate_password_hash("not-a-real-code")


@bp.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        register = request.form.get("register_number", "").strip().upper()[:20]
        roll = request.form.get("roll_number", "").strip()[:20]
        code = request.form.get("access_code", "").strip().upper()[:20]
        keys = [f"portal-ip:{request.remote_addr}", f"portal:{register or roll}"]
        if too_many_attempts(keys[0], 30) or too_many_attempts(keys[1]):
            flash("Too many attempts. Try again in 15 minutes.", "danger")
        else:
            student = None
            if register:
                student = Student.query.filter_by(register_number=register).first()
            elif roll:
                student = Student.query.filter_by(roll_number=roll).first()
            stored = student.access_code_hash if student and student.access_code_hash else _DUMMY
            if check_password_hash(stored, code) and student and student.access_code_hash:
                clear_failures(keys[1])
                session.pop("portal", None)
                session["portal"] = {"id": student.id, "at": time.time(), "code": stored[-12:]}
                return redirect(url_for("portal.results"))
            for key in keys:
                record_failure(key)
            flash("Those details do not match. Check your number and access code.", "danger")
    return render_template("student_portal.html", student=None)


@bp.route("/results")
def results():
    state = session.get("portal")
    student = db.session.get(Student, state["id"]) if state and time.time() - state["at"] < SESSION_SECONDS else None
    if not student or (student.access_code_hash or "")[-12:] != state["code"]:
        session.pop("portal", None)
        flash("Please sign in again.", "info")
        return redirect(url_for("portal.login"))
    published = StudentResult.query.filter_by(student_id=student.id, status="published").all()
    details = [(r, QuestionMark.query.filter_by(student_id=student.id, exam_id=r.exam_id).order_by(
        QuestionMark.part, QuestionMark.main_no, QuestionMark.sub_label, QuestionMark.division).all())
        for r in sorted(published, key=lambda r: r.exam.exam_date, reverse=True)]
    return render_template("student_portal.html", student=student, details=details)


@bp.post("/logout")
def logout():
    session.pop("portal", None)
    return redirect(url_for("portal.login"))
