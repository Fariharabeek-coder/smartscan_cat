from datetime import datetime

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from database import db


def fk(target, **kw):
    ondelete = kw.pop("ondelete", "RESTRICT")
    return db.Column(db.Integer, db.ForeignKey(target, ondelete=ondelete), **kw)


class Stamped:
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)


class AdminUser(Stamped, UserMixin, db.Model):
    __tablename__ = "admin_users"
    username = db.Column(db.String(50), unique=True, nullable=False)
    full_name = db.Column(db.String(100), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="admin")

    def set_password(self, raw):
        self.password_hash = generate_password_hash(raw)

    def check_password(self, raw):
        return check_password_hash(self.password_hash, raw)


class Department(Stamped, db.Model):
    __tablename__ = "departments"
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)


class Subject(Stamped, db.Model):
    __tablename__ = "subjects"
    code = db.Column(db.String(20), unique=True, nullable=False)
    title = db.Column(db.String(150), nullable=False)


class Student(Stamped, db.Model):
    __tablename__ = "students"
    register_number = db.Column(db.String(20), unique=True, nullable=False)
    roll_number = db.Column(db.String(20), unique=True)
    name = db.Column(db.String(100), nullable=False, index=True)
    department_id = fk("departments.id", index=True)
    semester = db.Column(db.SmallInteger, index=True)
    year = db.Column(db.SmallInteger)
    section = db.Column(db.String(10))
    access_code_hash = db.Column(db.String(255))
    department = db.relationship(Department)


class Examination(Stamped, db.Model):
    __tablename__ = "examinations"
    __table_args__ = (db.UniqueConstraint("cat_type", "subject_id", "department_id", "semester", "exam_date",
                                          name="uq_exam"),)
    cat_type = db.Column(db.String(10), nullable=False, index=True)
    subject_id = fk("subjects.id", nullable=False, index=True)
    department_id = fk("departments.id", nullable=False)
    semester = db.Column(db.SmallInteger, nullable=False, index=True)
    exam_date = db.Column(db.Date, nullable=False)
    session = db.Column(db.String(2), nullable=False, default="FN")
    either_or = db.Column(db.Boolean, nullable=False, default=True)
    subject = db.relationship(Subject)
    department = db.relationship(Department)
    questions = db.relationship("QuestionTemplate", cascade="all, delete-orphan",
                                order_by="QuestionTemplate.sort_order")

    @property
    def name(self):
        return f"{self.cat_type} - {self.subject.code} - {self.department.code} Sem {self.semester} ({self.exam_date:%d-%m-%Y})"


class QuestionTemplate(Stamped, db.Model):
    __tablename__ = "exam_question_templates"
    __table_args__ = (db.UniqueConstraint("exam_id", "main_no", "sub_label", "division", name="uq_question"),)
    exam_id = fk("examinations.id", ondelete="CASCADE", nullable=False)
    part = db.Column(db.String(2), nullable=False)  # A or BC
    main_no = db.Column(db.SmallInteger, nullable=False)
    sub_label = db.Column(db.String(5), nullable=False, default="")
    division = db.Column(db.String(5), nullable=False, default="")
    max_marks = db.Column(db.Numeric(5, 1), nullable=False)
    sort_order = db.Column(db.SmallInteger, nullable=False, default=0)

    @property
    def label(self):
        out = f"Q{self.main_no}"
        if self.sub_label:
            out += f"({self.sub_label})"
        if self.division:
            out += f"({self.division})"
        return out


class AnswerSheet(Stamped, db.Model):
    __tablename__ = "answer_sheets"
    exam_id = fk("examinations.id", nullable=False, index=True)
    student_id = fk("students.id", index=True)
    original_path = db.Column(db.String(255), nullable=False)
    page_image_path = db.Column(db.String(255))
    processed_path = db.Column(db.String(255))
    original_filename = db.Column(db.String(255), nullable=False)
    source = db.Column(db.String(10), nullable=False, default="upload")
    page_count = db.Column(db.SmallInteger, nullable=False, default=1)
    front_page = db.Column(db.SmallInteger, nullable=False, default=1)
    status = db.Column(db.String(20), nullable=False, default="uploaded", index=True)
    engine = db.Column(db.String(40))
    extraction_json = db.Column(db.Text(16_000_000))
    error_message = db.Column(db.Text)
    uploaded_by = fk("admin_users.id", nullable=False)
    exam = db.relationship(Examination)
    student = db.relationship(Student)


class QuestionMark(Stamped, db.Model):
    __tablename__ = "question_marks"
    __table_args__ = (db.UniqueConstraint("student_id", "exam_id", "main_no", "sub_label", "division",
                                          name="uq_mark"),)
    student_id = fk("students.id", nullable=False)
    exam_id = fk("examinations.id", nullable=False, index=True)
    answer_sheet_id = fk("answer_sheets.id")
    part = db.Column(db.String(2), nullable=False)
    main_no = db.Column(db.SmallInteger, nullable=False)
    sub_label = db.Column(db.String(5), nullable=False, default="")
    division = db.Column(db.String(5), nullable=False, default="")
    marks_obtained = db.Column(db.Numeric(5, 1))  # NULL means not attempted, never "unreadable"
    max_marks = db.Column(db.Numeric(5, 1), nullable=False)
    attempt_status = db.Column(db.String(15), nullable=False)
    ocr_confidence = db.Column(db.Float)
    verification_status = db.Column(db.String(15), nullable=False, default="verified")


class StudentResult(Stamped, db.Model):
    __tablename__ = "student_results"
    __table_args__ = (db.UniqueConstraint("student_id", "exam_id", name="uq_result"),)
    student_id = fk("students.id", nullable=False)
    exam_id = fk("examinations.id", nullable=False, index=True)
    answer_sheet_id = fk("answer_sheets.id")
    part_a_total = db.Column(db.Numeric(6, 1), nullable=False)
    part_bc_total = db.Column(db.Numeric(6, 1), nullable=False)
    grand_total = db.Column(db.Numeric(6, 1), nullable=False)
    max_total = db.Column(db.Numeric(6, 1), nullable=False)
    percentage = db.Column(db.Numeric(5, 2), nullable=False)
    written_total = db.Column(db.Numeric(6, 1))
    written_total_words = db.Column(db.String(100))
    pages_used = db.Column(db.SmallInteger)
    status = db.Column(db.String(15), nullable=False, default="verified", index=True)
    verified_by = fk("admin_users.id")
    published_at = db.Column(db.DateTime)
    student = db.relationship(Student)
    exam = db.relationship(Examination)


class ScanHistory(Stamped, db.Model):
    __tablename__ = "scanning_history"
    answer_sheet_id = fk("answer_sheets.id", ondelete="SET NULL", index=True)
    admin_id = fk("admin_users.id")
    file_name = db.Column(db.String(255))
    register_number = db.Column(db.String(20), index=True)
    exam_name = db.Column(db.String(200))
    action = db.Column(db.String(30), nullable=False)
    ocr_status = db.Column(db.String(20))
    extraction_status = db.Column(db.String(20))
    verification_status = db.Column(db.String(20))
    error_message = db.Column(db.Text)
    admin = db.relationship(AdminUser)
