"""Excel files are always rebuilt from the database, so they can never drift from it."""
import io
import re
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from models import QuestionMark, StudentResult

INCLUDED = ("approved", "published")
FIXED = ["Register Number", "Roll Number", "Department", "Semester", "Subject Code",
         "Subject Name", "CAT Type", "Date"]
TAIL = ["Part A Total", "Part B & C Total", "Grand Total", "Maximum Marks", "Percentage", "Status"]
HEAD_FILL = PatternFill("solid", fgColor="0B1F3A")
THIN = Side(style="thin", color="C9D3DF")


def safe(value):
    """Stop text such as =HYPERLINK(...) being run as a formula."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def _sheet_name(book, exam):
    base = re.sub(r"[\[\]:*?/\\]", "-", f"{exam.subject.code} {exam.cat_type}")[:27]
    name, n = base, 2
    while name in book.sheetnames:
        name, n = f"{base} {n}", n + 1
    return name


def style(sheet):
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEAD_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for row in sheet.iter_rows():
        for cell in row:
            cell.border = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
    for index, column in enumerate(sheet.iter_cols(), 1):
        width = max(len(str(c.value or "")) for c in column)
        sheet.column_dimensions[get_column_letter(index)].width = min(max(width + 3, 9), 34)
    sheet.freeze_panes = "C2"
    sheet.auto_filter.ref = sheet.dimensions


def _add_exam(book, exam, results):
    sheet = book.create_sheet(_sheet_name(book, exam))
    questions = exam.questions
    sheet.append(FIXED + [q.label for q in questions] + TAIL)
    for row, result in enumerate(results, 2):
        student = result.student
        marks = {(m.main_no, m.sub_label, m.division): m.marks_obtained for m in QuestionMark.query.filter_by(
            student_id=result.student_id, exam_id=exam.id)}
        values = [student.register_number, student.roll_number or "",
                  student.department.code if student.department else "", exam.semester, exam.subject.code,
                  exam.subject.title, exam.cat_type, exam.exam_date]
        values = [safe(v) for v in values]
        for q in questions:
            mark = marks.get((q.main_no, q.sub_label, q.division))
            values.append(float(mark) if mark is not None else None)
        # plain numbers, not formulas: every viewer (phone, preview, Protected View) can show them
        values += [float(result.part_a_total), float(result.part_bc_total), float(result.grand_total),
                   float(result.max_total), float(result.percentage), result.status.title()]
        sheet.append(values)
        sheet.cell(row, 8).number_format = "DD-MM-YYYY"
    style(sheet)


def build_workbook(exams=None, subject_id=None, student_id=None, exam_id=None):
    query = StudentResult.query.filter(StudentResult.status.in_(INCLUDED))
    if exam_id:
        query = query.filter_by(exam_id=exam_id)
    if student_id:
        query = query.filter_by(student_id=student_id)
    grouped = {}
    for result in query.order_by(StudentResult.exam_id):
        if subject_id and result.exam.subject_id != subject_id:
            continue
        grouped.setdefault(result.exam, []).append(result)
    book = Workbook()
    book.remove(book.active)
    for exam, results in grouped.items():
        _add_exam(book, exam, sorted(results, key=lambda r: r.student.register_number))
    if not book.sheetnames:
        sheet = book.create_sheet("No results")
        sheet.append(["No approved results yet (generated " + datetime.now().strftime("%d-%m-%Y %H:%M") + ")"])
    return book


def to_bytes(book):
    stream = io.BytesIO()
    book.save(stream)
    stream.seek(0)
    return stream


def refresh(export_dir, exam):
    """Rewrite the on-disk report for one exam and the combined report."""
    export_dir.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9 _-]", "-", f"{exam.subject.code} {exam.cat_type} exam {exam.id}")
    build_workbook(exam_id=exam.id).save(export_dir / f"{name}.xlsx")
    build_workbook().save(export_dir / "All results.xlsx")