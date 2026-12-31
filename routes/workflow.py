"""Saving verified marks, shared by the verification screen and the marks editor."""
from datetime import datetime

from flask import current_app
from flask_login import current_user

from database import db
from models import AnswerSheet, Department, QuestionMark, ScanHistory, Student, StudentResult
from routes.manage import fill_student, student_error
from security import to_int
from services import excel_service
from services.marks_calculation import calculate, to_marks


def log(sheet, action, register=None, error=None, verification=None):
    failed = action == "extraction failed"
    db.session.add(ScanHistory(
        answer_sheet_id=sheet.id, admin_id=current_user.id, file_name=sheet.original_filename,
        register_number=(register or (sheet.student.register_number if sheet.student else None) or "")[:20] or None,
        exam_name=sheet.exam.name, action=action,
        ocr_status="failed" if failed else ("done" if sheet.extraction_json else "pending"),
        extraction_status=sheet.status or "uploaded", verification_status=verification or "pending",
        error_message=error))


def refresh_excel(exam):
    try:
        excel_service.refresh(current_app.config["EXPORT_DIR"], exam)
    except OSError:
        current_app.logger.warning("Excel file is open or not writable; downloads are still up to date.")


def form_values(exam, form):
    return {q.label: {"status": form.get(f"status_{q.id}"), "marks": form.get(f"marks_{q.id}")}
            for q in exam.questions}


def form_written(exam, form):
    return {"part_a_total": form.get("part_a_total"), "part_bc_total": form.get("part_bc_total"),
            "grand_total": form.get("grand_total"),
            "main_totals": {str(q.main_no): form.get(f"main_total_{q.main_no}")
                            for q in exam.questions if q.part == "BC"}}


def write_marks(exam, student, sheet_id, form, confidences):
    """Validate and store marks plus totals. Caller commits."""
    summary = calculate(exam.questions, form_values(exam, form), exam.either_or, form_written(exam, form))
    if summary["errors"]:
        raise ValueError(" ".join(summary["errors"]))
    if summary["warnings"] and form.get("ack_mismatch") != "1":
        raise ValueError("Totals do not match. " + " ".join(summary["warnings"])
                         + " Check the sheet, then tick the confirmation box.")
    old = QuestionMark.query.filter_by(student_id=student.id, exam_id=exam.id)
    for mark in old.all():
        confidences.setdefault((mark.main_no, mark.sub_label, mark.division), mark.ocr_confidence)
    old.delete()
    for row in summary["rows"]:
        q = row["question"]
        db.session.add(QuestionMark(
            student_id=student.id, exam_id=exam.id, answer_sheet_id=sheet_id, part=q.part,
            main_no=q.main_no, sub_label=q.sub_label, division=q.division, marks_obtained=row["marks"],
            max_marks=q.max_marks, attempt_status=row["status"],
            ocr_confidence=confidences.get((q.main_no, q.sub_label, q.division))))
    result = StudentResult.query.filter_by(student_id=student.id, exam_id=exam.id).first() \
        or StudentResult(student_id=student.id, exam_id=exam.id)
    result.answer_sheet_id = sheet_id
    result.part_a_total, result.part_bc_total = summary["part_a"], summary["part_bc"]
    result.grand_total, result.max_total = summary["total"], summary["max"]
    result.percentage = summary["percentage"]
    result.written_total = to_marks(form.get("grand_total"))
    result.verified_by, result.published_at = current_user.id, None
    result.status = "approved" if form.get("action") == "approve" else "verified"
    db.session.add(result)
    return result


def save_from_sheet(sheet, form):
    exam = sheet.exam
    register = form.get("register_number", "").strip().upper()
    student = Student.query.filter_by(register_number=register).first()
    if not student:
        roll, name = form.get("roll_number", "").strip()[:20], form.get("name", "").strip()[:100]
        error = student_error(register, roll, name)
        if error:
            raise ValueError(error)
        department = db.session.get(Department, to_int(form.get("department_id")) or 0)
        student = Student()
        fill_student(student, register, roll, name, department.id if department else exam.department_id,
                     form.get("semester"), form.get("year"), form.get("section"))
        db.session.add(student)
        db.session.flush()
    previous = StudentResult.query.filter_by(answer_sheet_id=sheet.id).first()
    if previous and previous.student_id != student.id:  # register number corrected after a save
        QuestionMark.query.filter_by(student_id=previous.student_id, exam_id=previous.exam_id).delete()
        db.session.delete(previous)
        db.session.flush()
    existing = StudentResult.query.filter_by(student_id=student.id, exam_id=exam.id).first()
    if existing and existing.answer_sheet_id != sheet.id and form.get("replace") != "1":
        raise ValueError(f"{student.register_number} already has marks for this examination. Tick "
                         "'Replace existing marks' to overwrite them.")
    import json
    data = json.loads(sheet.extraction_json) if sheet.extraction_json else {}
    confidences = {(q.main_no, q.sub_label, q.division): data.get("marks", {}).get(q.label, {}).get("confidence")
                   for q in exam.questions}
    result = write_marks(exam, student, sheet.id, form, confidences)
    result.pages_used = to_int(form.get("pages_used"), 0, 200)
    result.written_total_words = form.get("grand_total_words", "").strip()[:100] or None
    sheet.student, sheet.status = student, "approved" if result.status == "approved" else "extracted"
    log(sheet, f"marks {result.status}", register=register, verification=result.status)
    db.session.commit()
    return result


def set_status(result, status):
    """approve / publish / unpublish / reject, only along allowed transitions."""
    allowed = {"approved": ("verified",), "published": ("approved",), "rejected": ("verified", "approved",
                                                                                "published"),
               "unpublished": ("published",)}
    if result.status not in allowed.get(status, ()):
        return False
    result.status = "approved" if status == "unpublished" else status
    result.published_at = datetime.now() if status == "published" else None
    sheet = db.session.get(AnswerSheet, result.answer_sheet_id) if result.answer_sheet_id else None
    if sheet:
        sheet.status = "rejected" if status == "rejected" else "approved"
        log(sheet, status, verification=result.status)
    return True
