"""Capture/upload -> preview -> extract -> verify -> save."""
import json
import uuid

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request,
                   send_file, url_for)
from flask_login import current_user
from werkzeug.utils import secure_filename

from database import db
from models import (AnswerSheet, Department, Examination, QuestionMark, ScanHistory, Student, StudentResult)
from routes import workflow
from routes.auth import admin_required
from security import to_int
from services import ai_extraction, image_processing

bp = Blueprint("scan", __name__)


def upload_root():
    root = current_app.config["UPLOAD_DIR"]
    root.mkdir(parents=True, exist_ok=True)
    return root


def path_of(name):
    return upload_root() / name


def all_exams():
    return Examination.query.order_by(Examination.exam_date.desc()).all()


@bp.route("/scan")
@admin_required
def scan():
    return render_template("scan.html", exams=all_exams())


@bp.route("/upload", methods=["GET", "POST"])
@admin_required
def upload():
    if request.method == "GET":
        return render_template("upload.html", exams=all_exams(),
                               max_mb=current_app.config["MAX_CONTENT_LENGTH"] // 1048576)
    exam = db.session.get(Examination, to_int(request.form.get("exam_id")) or 0)
    file = request.files.get("file")
    source = "camera" if request.form.get("source") == "camera" else "upload"
    back = url_for("scan.scan" if source == "camera" else "scan.upload")
    if not exam or not file or not file.filename:
        flash("Choose an examination and a file.", "danger")
        return redirect(back)
    ext = file.filename.rsplit(".", 1)[-1].lower()
    if ext not in ("jpg", "jpeg", "png", "pdf"):
        flash("Only JPG, JPEG, PNG and PDF files are allowed.", "danger")
        return redirect(back)
    stored = f"{uuid.uuid4().hex}.{ext}"
    file.save(path_of(stored))
    try:
        pages = image_processing.validate_upload(path_of(stored), ext)
    except ValueError as error:
        path_of(stored).unlink(missing_ok=True)
        flash(str(error), "danger")
        return redirect(back)
    sheet = AnswerSheet(exam=exam, original_path=stored, page_count=pages, source=source,
                        original_filename=secure_filename(file.filename) or stored,
                        uploaded_by=current_user.id)
    db.session.add(sheet)
    db.session.flush()
    workflow.log(sheet, "uploaded")
    db.session.commit()
    return redirect(url_for("scan.preview", sheet_id=sheet.id))


@bp.route("/sheets/<int:sheet_id>/preview")
@admin_required
def preview(sheet_id):
    sheet = db.get_or_404(AnswerSheet, sheet_id)
    return render_template("preview.html", sheet=sheet, is_pdf=sheet.original_path.endswith(".pdf"))


@bp.route("/sheets/<int:sheet_id>/page/<int:page_no>")
@admin_required
def pdf_page(sheet_id, page_no):
    sheet = db.get_or_404(AnswerSheet, sheet_id)
    if not sheet.original_path.endswith(".pdf") or not 1 <= page_no <= sheet.page_count:
        abort(404)
    name = f"{sheet.original_path[:-4]}-p{page_no}.jpg"
    if not path_of(name).exists():
        image_processing.render_pdf_page(path_of(sheet.original_path), page_no, path_of(name))
    return send_file(path_of(name))


@bp.route("/sheets/<int:sheet_id>/file/<kind>")
@admin_required
def sheet_file(sheet_id, kind):
    sheet = db.get_or_404(AnswerSheet, sheet_id)
    name = {"original": sheet.original_path, "page": sheet.page_image_path,
            "processed": sheet.processed_path}.get(kind)
    if not name or not path_of(name).exists():
        abort(404)
    return send_file(path_of(name), as_attachment=name.endswith(".pdf") and "download" in request.args)


@bp.post("/sheets/<int:sheet_id>/prepare")
@admin_required
def prepare(sheet_id):
    sheet = db.get_or_404(AnswerSheet, sheet_id)
    front = to_int(request.form.get("front_page"), 1, sheet.page_count) or 1
    try:
        source = path_of(sheet.original_path)
        if sheet.original_path.endswith(".pdf"):
            source = path_of(f"{sheet.original_path[:-4]}-p{front}.jpg")
            image_processing.render_pdf_page(path_of(sheet.original_path), front, source)
        crop = json.loads(request.form.get("crop") or "null")
        name = f"{sheet.original_path.rsplit('.', 1)[0]}-front.jpg"
        image_processing.apply_edits(source, path_of(name), to_int(request.form.get("rotate")) or 0,
                                     crop, request.form.get("enhance") == "1")
    except Exception:
        current_app.logger.exception("prepare failed")
        flash("The image could not be prepared. Upload it again.", "danger")
        return redirect(url_for("scan.preview", sheet_id=sheet.id))
    sheet.front_page, sheet.page_image_path = front, name
    db.session.commit()
    return redirect(url_for("scan.processing", sheet_id=sheet.id))


@bp.route("/sheets/<int:sheet_id>/processing")
@admin_required
def processing(sheet_id):
    return render_template("processing.html", sheet=db.get_or_404(AnswerSheet, sheet_id))


@bp.post("/api/sheets/<int:sheet_id>/extract")
@admin_required
def extract(sheet_id):
    sheet = db.get_or_404(AnswerSheet, sheet_id)
    if not sheet.page_image_path:
        return jsonify(ok=False, error="Confirm the preview first."), 400
    processed_name = sheet.page_image_path.replace("-front.jpg", "-processed.jpg")
    try:
        processed = image_processing.process(path_of(sheet.page_image_path), path_of(processed_name))
        sheet.processed_path = processed_name
        result, engine, _notes = ai_extraction.extract(processed, sheet.exam.questions, current_app.config,
            (sheet.exam.subject.code, sheet.exam.subject.title))
    except (ai_extraction.ExtractionError, ValueError) as error:
        message = str(error)
    except Exception:
        current_app.logger.exception("extraction failed")
        message = "Processing failed unexpectedly. See the server console."
    else:
        sheet.status, sheet.engine, sheet.error_message = "extracted", engine, None
        sheet.extraction_json = json.dumps(result)
        register = result["student"]["register_number"]["value"]
        workflow.log(sheet, "extracted", register=register)
        db.session.commit()
        return jsonify(ok=True, next=url_for("scan.verify", sheet_id=sheet.id))
    sheet.status, sheet.error_message = "failed", message
    workflow.log(sheet, "extraction failed", error=message)
    db.session.commit()
    return jsonify(ok=False, error=message, manual=url_for("scan.verify", sheet_id=sheet.id)), 422


@bp.route("/sheets/<int:sheet_id>/verify")
@admin_required
def verify(sheet_id):
    sheet = db.get_or_404(AnswerSheet, sheet_id)
    if not sheet.page_image_path:
        return redirect(url_for("scan.preview", sheet_id=sheet.id))
    data = json.loads(sheet.extraction_json) if sheet.extraction_json else \
        ai_extraction.validate({}, sheet.exam.questions)
    values, meta = data["marks"], data["student"]
    result = StudentResult.query.filter_by(answer_sheet_id=sheet.id).first()
    if result:  # already saved once: show the verified values, not the raw OCR
        marks = QuestionMark.query.filter_by(student_id=result.student_id, exam_id=result.exam_id).all()
        by_key = {(m.main_no, m.sub_label, m.division): m for m in marks}
        values = {}
        for q in sheet.exam.questions:
            m = by_key.get((q.main_no, q.sub_label, q.division))
            if m:
                values[q.label] = {"status": m.attempt_status, "confidence": 1,
                                   "marks": None if m.marks_obtained is None else str(m.marks_obtained)}
    return render_template("verification.html", sheet=sheet, data=data, values=values, meta=meta,
                           result=result, exams=all_exams(),
                           departments=Department.query.order_by(Department.code).all())


@bp.route("/api/student")
@admin_required
def student_lookup():
    s = Student.query.filter_by(register_number=request.args.get("register", "").strip().upper()).first()
    if not s:
        return jsonify(found=False)
    return jsonify(found=True, roll_number=s.roll_number or "", name=s.name, department_id=s.department_id,
                   semester=s.semester, year=s.year, section=s.section or "")


@bp.post("/sheets/<int:sheet_id>/save")
@admin_required
def save(sheet_id):
    sheet = db.get_or_404(AnswerSheet, sheet_id)
    try:
        result = workflow.save_from_sheet(sheet, request.form)
    except ValueError as error:
        db.session.rollback()
        return jsonify(ok=False, error=str(error)), 422
    except Exception:
        db.session.rollback()
        current_app.logger.exception("save failed")
        return jsonify(ok=False, error="The database rejected the save. Nothing was changed."), 500
    workflow.refresh_excel(sheet.exam)
    flash(f"Marks saved as {result.status}.", "success")
    return jsonify(ok=True, next=url_for("results.results"))


@bp.post("/sheets/<int:sheet_id>/exam")
@admin_required
def change_exam(sheet_id):
    sheet = db.get_or_404(AnswerSheet, sheet_id)
    exam = db.get_or_404(Examination, to_int(request.form.get("exam_id")) or 0)
    if StudentResult.query.filter_by(answer_sheet_id=sheet.id).first():
        flash("Marks are already saved for this sheet, so its examination cannot change.", "danger")
        return redirect(url_for("scan.verify", sheet_id=sheet.id))
    sheet.exam, sheet.extraction_json, sheet.status = exam, None, "uploaded"
    db.session.commit()
    return redirect(url_for("scan.processing", sheet_id=sheet.id))


@bp.post("/sheets/<int:sheet_id>/reject")
@admin_required
def reject(sheet_id):
    sheet = db.get_or_404(AnswerSheet, sheet_id)
    result = StudentResult.query.filter_by(answer_sheet_id=sheet.id).first()
    sheet.status = "rejected"
    if result:
        result.status, result.published_at = "rejected", None
    workflow.log(sheet, "rejected", verification="rejected")
    db.session.commit()
    workflow.refresh_excel(sheet.exam)
    flash("Extraction rejected.", "info")
    return redirect(url_for("main.history"))


@bp.post("/sheets/<int:sheet_id>/delete")
@admin_required
def delete_sheet(sheet_id):
    sheet = db.get_or_404(AnswerSheet, sheet_id)
    if (StudentResult.query.filter_by(answer_sheet_id=sheet.id).first()
            or QuestionMark.query.filter_by(answer_sheet_id=sheet.id).first()):
        flash("Marks were saved from this sheet, so it is kept as evidence.", "danger")
        return redirect(url_for("main.history"))
    stem = sheet.original_path.rsplit(".", 1)[0]
    workflow.log(sheet, "removed")
    db.session.flush()
    ScanHistory.query.filter_by(answer_sheet_id=sheet.id).update({"answer_sheet_id": None})
    db.session.delete(sheet)
    db.session.commit()
    for path in upload_root().glob(f"{stem}*"):
        path.unlink(missing_ok=True)
    flash("Upload removed. You can upload the document again.", "info")
    return redirect(url_for("scan.upload"))
