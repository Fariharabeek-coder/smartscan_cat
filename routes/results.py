"""Marks management, results approval/publication and Excel downloads."""
from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, send_file, url_for

from database import db
from models import (AnswerSheet, Examination, QuestionMark, Student, StudentResult, Subject)
from routes import workflow
from routes.auth import admin_required
from security import to_int
from services import excel_service
from services.marks_calculation import calculate, summary_json

bp = Blueprint("results", __name__)


def filtered():
    a = request.args
    query = StudentResult.query.join(Student).join(Examination)
    if a.get("register", "").strip():
        query = query.filter(Student.register_number.contains(a["register"].strip(), autoescape=True))
    if a.get("roll", "").strip():
        query = query.filter(Student.roll_number.contains(a["roll"].strip(), autoescape=True))
    if a.get("cat"):
        query = query.filter(Examination.cat_type == a["cat"])
    if to_int(a.get("subject")):
        query = query.filter(Examination.subject_id == to_int(a["subject"]))
    if to_int(a.get("semester")):
        query = query.filter(Examination.semester == to_int(a["semester"]))
    if a.get("status"):
        query = query.filter(StudentResult.status == a["status"])
    return query.order_by(Examination.exam_date.desc(), Student.register_number).paginate(
        page=a.get("page", 1, type=int), per_page=50, error_out=False)


def marks_of(result):
    return QuestionMark.query.filter_by(student_id=result.student_id, exam_id=result.exam_id).order_by(
        QuestionMark.part, QuestionMark.main_no, QuestionMark.sub_label, QuestionMark.division).all()


@bp.route("/marks")
@admin_required
def marks():
    page = filtered()
    return render_template("marks.html", page=page, details={r.id: marks_of(r) for r in page.items},
                           subjects=Subject.query.order_by(Subject.code).all(), edit=None)


@bp.route("/marks/<int:result_id>", methods=["GET", "POST"])
@admin_required
def edit_marks(result_id):
    result = db.get_or_404(StudentResult, result_id)
    if request.method == "POST":
        try:
            form = request.form.copy()
            workflow.write_marks(result.exam, result.student, result.answer_sheet_id, form, {})
            sheet = db.session.get(AnswerSheet, result.answer_sheet_id) if result.answer_sheet_id else None
            if sheet:
                sheet.status = "approved" if result.status == "approved" else "extracted"
                workflow.log(sheet, "marks edited", verification=result.status)
            db.session.commit()
        except ValueError as error:
            db.session.rollback()
            return jsonify(ok=False, error=str(error)), 422
        workflow.refresh_excel(result.exam)
        flash(f"Marks updated and saved as {result.status}.", "success")
        return jsonify(ok=True, next=url_for("results.marks"))
    by_key = {(m.main_no, m.sub_label, m.division): m for m in marks_of(result)}
    values = {}
    for q in result.exam.questions:
        m = by_key.get((q.main_no, q.sub_label, q.division))
        if m:
            values[q.label] = {"status": m.attempt_status, "confidence": 1,
                               "marks": None if m.marks_obtained is None else str(m.marks_obtained)}
    history = StudentResult.query.filter_by(student_id=result.student_id).all()
    return render_template("marks.html", edit=result, values=values, history=history)


@bp.post("/api/recalc/<int:exam_id>")
@admin_required
def recalc(exam_id):
    exam = db.get_or_404(Examination, exam_id)
    return jsonify(summary_json(calculate(exam.questions, workflow.form_values(exam, request.form),
                                          exam.either_or, workflow.form_written(exam, request.form))))


@bp.route("/results")
@admin_required
def results():
    pending = AnswerSheet.query.filter(AnswerSheet.status == "extracted", ~AnswerSheet.id.in_(
        db.session.query(StudentResult.answer_sheet_id).filter(StudentResult.answer_sheet_id.isnot(None)))).all()
    return render_template("results.html", page=filtered(), pending=pending,
                           subjects=Subject.query.order_by(Subject.code).all())


@bp.post("/results/action")
@admin_required
def action():
    status = request.form.get("action")
    if status not in ("approved", "published", "unpublished", "rejected"):
        abort(400)
    ids = [to_int(i) for i in request.form.getlist("ids")]
    changed, exams, no_code = 0, set(), 0
    for result in StudentResult.query.filter(StudentResult.id.in_([i for i in ids if i])):
        if workflow.set_status(result, status):
            changed += 1
            exams.add(result.exam)
            no_code += status == "published" and not result.student.access_code_hash
    db.session.commit()
    for exam in exams:
        workflow.refresh_excel(exam)
    flash(f"{changed} result(s) {status}. {len(ids) - changed} skipped (wrong current state).",
          "success" if changed else "warning")
    if no_code:
        flash(f"{no_code} of these students have no access code yet. Generate codes in Student Management.",
              "warning")
    return redirect(request.referrer or url_for("results.results"))


@bp.route("/excel")
@admin_required
def excel():
    return render_template("excel_reports.html",
                           exams=Examination.query.order_by(Examination.exam_date.desc()).all(),
                           subjects=Subject.query.order_by(Subject.code).all())


@bp.route("/excel/download")
@admin_required
def download():
    a = request.args
    scope = {"exam_id": to_int(a.get("exam_id")), "subject_id": to_int(a.get("subject_id"))}
    if a.get("register"):
        student = Student.query.filter_by(register_number=a["register"].strip().upper()).first()
        if not student:
            flash("No student with that register number.", "warning")
            return redirect(url_for("results.excel"))
        scope["student_id"] = student.id
    name = "results"
    if scope.get("student_id"):
        name = f"student {student.register_number}"
    elif scope["exam_id"]:
        name = f"exam {scope['exam_id']}"
    elif scope["subject_id"]:
        name = f"subject {scope['subject_id']}"
    return send_file(excel_service.to_bytes(excel_service.build_workbook(**scope)), as_attachment=True,
                     download_name=f"SmartScan {name}.xlsx")
