"""Student and examination management."""
from datetime import datetime
from decimal import Decimal

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from openpyxl import Workbook, load_workbook

from database import db
from models import (AnswerSheet, Department, Examination, QuestionMark, QuestionTemplate, Student,
                    StudentResult, Subject)
from routes.auth import admin_required
from security import new_access_code, to_int
from services import excel_service
from services.marks_calculation import to_marks
from werkzeug.security import generate_password_hash

bp = Blueprint("manage", __name__)
COLUMNS = ["Register Number", "Roll Number", "Department Code", "Semester", "Year", "Section"]


def student_error(register, roll, name, current_id=None):
    if not (register.isalnum() and 4 <= len(register) <= 20):
        return "Register number must be 4 to 20 letters or digits."
    other = Student.query.filter(Student.register_number == register).first()
    if other and other.id != current_id:
        return f"Register number {register} already exists."
    if roll:
        other = Student.query.filter(Student.roll_number == roll).first()
        if other and other.id != current_id:
            return f"Roll number {roll} already belongs to another student."
    return None


def fill_student(student, register, roll, name, department_id, semester, year, section):
    student.register_number, student.roll_number, student.name = register, roll or None, name
    student.department_id = department_id
    student.semester, student.year = to_int(semester, 1, 10), to_int(year, 1, 5)
    student.section = str(section or "").strip()[:10] or None


@bp.route("/students", methods=["GET", "POST"])
@admin_required
def students():
    if request.method == "POST":
        f = request.form
        student = db.get_or_404(Student, to_int(f.get("id"))) if f.get("id") else Student()
        register, roll = f.get("register_number", "").strip().upper(), f.get("roll_number", "").strip()[:20]
        name = student.name or ""
        error = student_error(register, roll, name, student.id)
        if error:
            flash(error, "danger")
        else:
            department = db.session.get(Department, to_int(f.get("department_id")) or 0)
            fill_student(student, register, roll, name, department.id if department else None,
                         f.get("semester"), f.get("year"), f.get("section"))
            db.session.add(student)
            db.session.commit()
            flash("Student saved.", "success")
        return redirect(url_for("manage.students"))
    q = request.args.get("q", "").strip()
    query = Student.query
    if q:
        query = query.filter(db.or_(Student.register_number.contains(q, autoescape=True),
                                    Student.roll_number.contains(q, autoescape=True)))
    for name in ("department_id", "semester"):
        value = to_int(request.args.get(name))
        if value:
            query = query.filter(getattr(Student, name) == value)
    page = query.order_by(Student.register_number).paginate(page=request.args.get("page", 1, type=int),
                                                            per_page=25, error_out=False)
    edit = db.session.get(Student, to_int(request.args.get("edit")) or 0)
    return render_template("students.html", page=page, edit=edit, q=q,
                           departments=Department.query.order_by(Department.code).all())


@bp.post("/students/<int:student_id>/delete")
@admin_required
def delete_student(student_id):
    student = db.get_or_404(Student, student_id)
    if (StudentResult.query.filter_by(student_id=student_id).first()
            or AnswerSheet.query.filter_by(student_id=student_id).first()):
        flash("This student has examination records, so they cannot be deleted.", "danger")
    else:
        db.session.delete(student)
        db.session.commit()
        flash("Student deleted.", "success")
    return redirect(url_for("manage.students"))


@bp.route("/students/<int:student_id>")
@admin_required
def student_history(student_id):
    return render_template("student_history.html", student=db.get_or_404(Student, student_id),
                           results=StudentResult.query.filter_by(student_id=student_id).all())


def codes_workbook(students):
    """Creates new access codes. Only the hash is stored, so this file is the only copy."""
    book = Workbook()
    sheet = book.active
    sheet.title = "Access codes"
    sheet.append(["Register Number", "Roll Number", "Access Code"])
    for student in students:
        code = new_access_code()
        student.access_code_hash = generate_password_hash(code)
        sheet.append([excel_service.safe(v) for v in
                      (student.register_number, student.roll_number or "", code)])
    db.session.commit()
    excel_service.style(sheet)
    return send_file(excel_service.to_bytes(book), as_attachment=True, download_name="access codes.xlsx")


@bp.post("/students/codes")
@admin_required
def access_codes():
    one = to_int(request.form.get("student_id"))
    if one:
        students = [db.get_or_404(Student, one)]
    elif request.form.get("scope") == "missing":
        students = Student.query.filter(Student.access_code_hash.is_(None)).all()
    else:
        abort(400)
    if not students:
        flash("Every student already has an access code.", "info")
        return redirect(url_for("manage.students"))
    return codes_workbook(students)


@bp.route("/students/template")
@admin_required
def import_template():
    book = Workbook()
    book.active.append(COLUMNS)
    excel_service.style(book.active)
    return send_file(excel_service.to_bytes(book), as_attachment=True, download_name="student import.xlsx")


@bp.post("/students/import")
@admin_required
def import_students():
    upload = request.files.get("file")
    if not upload or not upload.filename.lower().endswith(".xlsx"):
        flash("Choose an .xlsx file.", "danger")
        return redirect(url_for("manage.students"))
    try:
        rows = load_workbook(upload, read_only=True, data_only=True).active.iter_rows(values_only=True)
        header = [str(c or "").strip() for c in next(rows)]
        index = {name: header.index(name) for name in COLUMNS}
    except Exception:
        flash("The file must use the columns in the import template.", "danger")
        return redirect(url_for("manage.students"))
    departments = {d.code.upper(): d.id for d in Department.query}
    added, problems = 0, []
    for number, row in enumerate(rows, 2):
        cell = lambda name: str(row[index[name]] if index[name] < len(row) and row[index[name]] is not None
                                else "").strip()
        if not any(row):
            continue
        register, roll, name = cell("Register Number").upper(), cell("Roll Number")[:20], ""
        error = student_error(register, roll, name)
        if not error and cell("Department Code").upper() not in departments:
            error = "Unknown department code."
        if error:
            problems.append(f"Row {number}: {error}")
            continue
        student = Student()
        fill_student(student, register, roll, name, departments[cell("Department Code").upper()],
                     cell("Semester"), cell("Year"), cell("Section"))
        db.session.add(student)
        db.session.flush()
        added += 1
    db.session.commit()
    flash(f"Imported {added} students.", "success")
    if problems:
        flash("Skipped: " + " | ".join(problems[:8]) + (f" and {len(problems) - 8} more" if len(problems) > 8 else ""),
              "warning")
    return redirect(url_for("manage.students"))


def parse_pattern(form):
    """Read the question rows posted by the pattern editor."""
    rows, seen = [], set()
    columns = [form.getlist(k) for k in ("part", "main_no", "sub_label", "division", "max_marks")]
    for order, (part, main, sub, division, maximum) in enumerate(zip(*columns)):
        main, maximum = to_int(main, 1, 99), to_marks(maximum)
        sub, division = sub.strip().lower()[:5], division.strip().lower()[:5]
        if part not in ("A", "BC") or main is None or maximum is None or not Decimal(0) < maximum <= 100:
            raise ValueError(f"Question row {order + 1} is incomplete or has invalid marks.")
        if (main, sub, division) in seen:
            raise ValueError(f"Question row {order + 1} is a duplicate.")
        seen.add((main, sub, division))
        rows.append(QuestionTemplate(part=part, main_no=main, sub_label=sub, division=division,
                                     max_marks=maximum, sort_order=order))
    if not rows:
        raise ValueError("Add at least one question.")
    # Every row of one sub-question carries the same whole-question maximum.
    limits = {}
    for row in rows:
        limits[(row.main_no, row.sub_label)] = max(limits.get((row.main_no, row.sub_label), 0), row.max_marks)
    if any(limits[(r.main_no, r.sub_label)] != r.max_marks for r in rows if r.part == "BC"):
        raise ValueError("Rows (i) and (ii) of one sub-question must show the same maximum (the whole "
                         "sub-question's marks, for example 13).")
    return rows


def default_pattern():
    rows = [("A", n, "", "", 2) for n in range(1, 6)]
    rows += [("BC", main, sub, div, 14 if main == 8 else 13)
             for main in (6, 7, 8) for sub in "ab" for div in ("i", "ii")]
    return [QuestionTemplate(part=p, main_no=m, sub_label=s, division=d, max_marks=x) for p, m, s, d, x in rows]


@bp.route("/exams", methods=["GET", "POST"])
@admin_required
def exams():
    exam = db.session.get(Examination, to_int(request.values.get("edit")) or 0)
    if request.method == "POST":
        f = request.form
        try:
            code, title = f.get("subject_code", "").strip().upper()[:20], f.get("subject_title", "").strip()[:150]
            department = db.session.get(Department, to_int(f.get("department_id")) or 0)
            semester = to_int(f.get("semester"), 1, 10)
            cat, session_name = f.get("cat_type"), f.get("session")
            date = datetime.strptime(f.get("exam_date", ""), "%Y-%m-%d").date()
            if not (code and title and department and semester) or cat not in ("CAT I", "CAT II", "CAT III") \
                    or session_name not in ("FN", "AN"):
                raise ValueError("Fill in every examination field.")
            rows = parse_pattern(f)
            subject = Subject.query.filter_by(code=code).first() or Subject(code=code)
            subject.title = title
            db.session.add(subject)
            db.session.flush()
            clash = Examination.query.filter_by(cat_type=cat, subject_id=subject.id, department_id=department.id,
                                                semester=semester, exam_date=date).first()
            if clash and (not exam or clash.id != exam.id):
                raise ValueError("This examination already exists.")
            signature = lambda qs, either: (either, [(q.part, q.main_no, q.sub_label, q.division,
                                                      Decimal(q.max_marks)) for q in qs])
            either_or = f.get("either_or") == "1"
            changed = not exam or signature(exam.questions, exam.either_or) != signature(rows, either_or)
            if exam and changed and QuestionMark.query.filter_by(exam_id=exam.id).first():
                raise ValueError("Marks already exist, so the question pattern can no longer change.")
            exam = exam or Examination()
            exam.cat_type, exam.subject, exam.department, exam.semester = cat, subject, department, semester
            exam.exam_date, exam.session = date, session_name
            if changed:
                exam.either_or = either_or
                exam.questions.clear()
                db.session.flush()
                exam.questions.extend(rows)
            db.session.add(exam)
            db.session.commit()
            flash("Examination saved.", "success")
            return redirect(url_for("manage.exams"))
        except ValueError as error:
            db.session.rollback()
            flash(str(error) if "time data" not in str(error) else "Choose the examination date.", "danger")
            return redirect(url_for("manage.exams", edit=request.form.get("edit") or None))
    return render_template("exams.html", edit=exam, rows=exam.questions if exam else default_pattern(),
                           exams=Examination.query.order_by(Examination.exam_date.desc()).all(),
                           departments=Department.query.order_by(Department.code).all())


@bp.post("/exams/<int:exam_id>/delete")
@admin_required
def delete_exam(exam_id):
    exam = db.get_or_404(Examination, exam_id)
    if AnswerSheet.query.filter_by(exam_id=exam_id).first():
        flash("Answer sheets exist for this examination, so it cannot be deleted.", "danger")
    else:
        db.session.delete(exam)
        db.session.commit()
        flash("Examination deleted.", "success")
    return redirect(url_for("manage.exams"))
