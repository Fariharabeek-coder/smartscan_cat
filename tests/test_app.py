"""End-to-end tests. Set TEST_DATABASE_URL to an EMPTY throwaway MySQL database: tables are dropped.
Set TEST_SHEET to a front-page photo to include the real-photo test."""
import io
import json
import os
import re
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from database import db  # noqa: E402
from models import AdminUser, AnswerSheet, Department, Examination, QuestionMark, Student, StudentResult  # noqa: E402
from routes.manage import default_pattern  # noqa: E402
from services import ai_extraction  # noqa: E402
from services.marks_calculation import calculate  # noqa: E402

URL = os.getenv("TEST_DATABASE_URL")
SHEET = os.getenv("TEST_SHEET")
MARKS = {"Q1": 2, "Q2": 2, "Q3": 2, "Q4": 2, "Q5": 2, "Q6(a)(i)": 13, "Q7(a)(i)": 4, "Q7(a)(ii)": 5,
         "Q8(b)(i)": 9}


def values(marks=MARKS):
    return {q.label: {"status": "attempted" if q.label in marks else "not_attempted", "marks": marks.get(q.label)}
            for q in default_pattern()}


def test_totals_match_sample_sheet():
    r = calculate(default_pattern(), values(), written={"grand_total": "41", "main_totals": {"7": 9}})
    assert (r["part_a"], r["part_bc"], r["total"], r["max"]) == (10, 31, 41, 50)
    assert r["percentage"] == Decimal("82.00") and not r["errors"] and not r["warnings"]


def test_rules():
    q = default_pattern()
    assert calculate(q, values(), written={"grand_total": 40})["warnings"]
    assert calculate(q, values({**MARKS, "Q6(b)(i)": 3}))["errors"]          # both choices
    assert calculate(q, values({**MARKS, "Q7(a)(i)": 8}))["total"] == 45
    assert calculate(q, values({**MARKS, "Q7(a)(i)": 9}))["errors"]           # 9 + 5 > 13
    assert calculate(q, values({**MARKS, "Q1": 3}))["errors"]                 # above maximum
    unread = values()
    unread["Q1"] = {"status": "unreadable", "marks": None}
    assert calculate(q, unread)["errors"]                                     # never treated as zero


def test_model_output_is_not_trusted():
    out = ai_extraction.validate({"student": {"cat_type": {"value": "III", "confidence": 9}},
                                  "marks": [{"key": "Q1", "status": "attempted", "value": 99},
                                            {"key": "Q2", "status": "blank", "value": None}]}, default_pattern())
    assert out["marks"]["Q1"]["status"] == "unreadable"
    assert out["marks"]["Q2"]["status"] == "not_attempted"
    assert out["marks"]["Q3"]["status"] == "unreadable"
    assert out["student"]["cat_type"] == {"value": "CAT III", "confidence": 1.0}


@pytest.fixture
def app(tmp_path):
    if not URL:
        pytest.skip("TEST_DATABASE_URL not set")
    app = create_app({"SQLALCHEMY_DATABASE_URI": URL, "TESTING": True, "UPLOAD_DIR": tmp_path / "up",
                      "EXPORT_DIR": tmp_path / "out", "GEMINI_API_KEY": "", "AI_MODE": "local"})
    with app.app_context():
        db.drop_all()
        db.create_all()
        admin = AdminUser(username="admin", full_name="Admin")
        admin.set_password("test-password")
        db.session.add_all([admin, Department(code="M.E CSE", name="M.E CSE")])
        db.session.commit()
    yield app


def token(client, url="/login"):
    return re.search(r'name="_csrf" value="([^"]+)"', client.get(url).get_data(as_text=True)).group(1)


def signed_in(app):
    client = app.test_client()
    client.post("/login", data={"_csrf": token(client), "username": "admin", "password": "test-password"})
    return client, token(client, "/settings")


def make_exam(app, client, csrf):
    with app.app_context():
        department = Department.query.first().id
    rows = default_pattern()
    client.post("/exams", data={
        "_csrf": csrf, "cat_type": "CAT III", "subject_code": "24CPPC103", "subject_title": "Cloud Computing",
        "department_id": department, "semester": "1", "exam_date": "2026-12-14", "session": "FN",
        "either_or": "1", "part": [q.part for q in rows], "main_no": [q.main_no for q in rows],
        "sub_label": [q.sub_label for q in rows], "division": [q.division for q in rows],
        "max_marks": [q.max_marks for q in rows]})
    with app.app_context():
        return Examination.query.one().id


def image_bytes(fmt="JPEG"):
    stream = io.BytesIO()
    Image.open(SHEET).convert("RGB").save(stream, fmt) if SHEET else Image.new("RGB", (900, 1200), "white").save(stream, fmt)
    stream.seek(0)
    return stream


def upload(client, csrf, exam_id, stream, name):
    return client.post("/upload", data={"_csrf": csrf, "exam_id": exam_id, "file": (stream, name)},
                       content_type="multipart/form-data")


def mark_form(app, csrf, exam_id, **extra):
    with app.app_context():
        data = {"_csrf": csrf, "register_number": "999900000001", "roll_number": "04", "name": "Test Student",
                "action": "approve", "grand_total": "41", **extra}
        for q in db.session.get(Examination, exam_id).questions:
            data[f"status_{q.id}"] = "attempted" if q.label in MARKS else "not_attempted"
            data[f"marks_{q.id}"] = MARKS.get(q.label, "")
    return data


def test_auth_csrf_and_bad_files(app):
    anon = app.test_client()
    for url in ("/", "/students", "/excel/download", "/sheets/1/file/original"):
        assert anon.get(url).status_code == 302
    assert anon.post("/login", data={"username": "admin", "password": "test-password"}).status_code == 400
    client, csrf = signed_in(app)
    exam = make_exam(app, client, csrf)
    upload(client, csrf, exam, io.BytesIO(b"not an image"), "fake.jpg")
    upload(client, csrf, exam, io.BytesIO(b"MZ"), "virus.exe")
    upload(client, csrf, exam, io.BytesIO(b"%PDF-broken"), "bad.pdf")
    with app.app_context():
        assert AnswerSheet.query.count() == 0


def test_full_workflow(app):
    client, csrf = signed_in(app)
    exam = make_exam(app, client, csrf)
    response = upload(client, csrf, exam, image_bytes("PDF"), "booklet.pdf")
    assert "/preview" in response.location
    sheet = int(response.location.split("/")[-2])
    assert client.get(f"/sheets/{sheet}/preview").status_code == 200
    assert client.get(f"/sheets/{sheet}/page/1").status_code == 200
    client.post(f"/sheets/{sheet}/prepare", data={"_csrf": csrf, "front_page": 1, "rotate": 0, "crop": "null"})
    reply = client.post(f"/api/sheets/{sheet}/extract", headers={"X-CSRF-Token": csrf})
    assert reply.get_json()["ok"], reply.get_json()
    assert client.get(f"/sheets/{sheet}/verify").status_code == 200
    with app.app_context():
        read = json.loads(db.session.get(AnswerSheet, sheet).extraction_json)["marks"]
    if SHEET:  # local reading may miss values, but must never be confidently wrong
        for label, entry in read.items():
            if label not in MARKS:
                assert entry["status"] == "not_attempted", label
            elif entry["confidence"] >= 0.8:
                assert entry["marks"] == str(MARKS[label]), label
    bad = mark_form(app, csrf, exam, grand_total="40")
    assert client.post(f"/sheets/{sheet}/save", data=bad).status_code == 422     # mismatch needs a tick
    saved = client.post(f"/sheets/{sheet}/save", data=mark_form(app, csrf, exam))
    assert saved.get_json()["ok"], saved.get_json()
    client.post(f"/sheets/{sheet}/save", data=mark_form(app, csrf, exam))        # saving twice
    with app.app_context():
        assert Student.query.count() == 1 and StudentResult.query.count() == 1
        assert QuestionMark.query.count() == 17
        result = StudentResult.query.one()
        assert (result.grand_total, result.status) == (41, "approved")
        result_id, student_id = result.id, result.student_id

    book = load_workbook(io.BytesIO(client.get(f"/excel/download?exam_id={exam}").data))
    row = [c.value for c in book.active[2]]
    assert row[0] == "999900000001" and book.active.max_row == 2 and any(str(v).startswith("=SUM") for v in row)

    codes = client.post("/students/codes", data={"_csrf": csrf, "student_id": student_id})
    code = load_workbook(io.BytesIO(codes.data)).active["C2"].value
    student = app.test_client()
    login = {"register_number": "999900000001", "access_code": code}
    student.post("/portal/", data={"_csrf": token(student, "/portal/"), **login})
    assert "Cloud Computing" not in student.get("/portal/results").get_data(as_text=True)  # not published yet
    client.post("/results/action", data={"_csrf": csrf, "action": "published", "ids": result_id})
    assert "Cloud Computing" in student.get("/portal/results").get_data(as_text=True)
    stranger = app.test_client()
    stranger.post("/portal/", data={"_csrf": token(stranger, "/portal/"), "roll_number": "04",
                                    "access_code": "WRONG123"})
    assert stranger.get("/portal/results").status_code == 302
    assert student.get("/students").status_code == 302

    edit = mark_form(app, csrf, exam, action="approve", grand_total="")
    with app.app_context():
        q1 = db.session.get(Examination, exam).questions[0].id
    edit[f"marks_{q1}"] = 1
    assert client.post(f"/marks/{result_id}", data=edit).get_json()["ok"]
    book = load_workbook(io.BytesIO(client.get("/excel/download").data))
    assert book.active.max_row == 2 and 1.0 in [c.value for c in book.active[2]]
    assert "Cloud Computing" not in student.get("/portal/results").get_data(as_text=True)  # withdrawn

    for url in ("/", "/scan", "/upload", "/students", f"/students/{student_id}", "/exams", "/marks",
                f"/marks/{result_id}", "/results", "/excel", "/history", "/settings"):
        assert client.get(url).status_code == 200, url


def test_gemini_path_with_simulated_reply(app, monkeypatch):
    """Checks request building, validation and cell cross-check. It does not test Google's accuracy."""
    def fake(key, model, prompt, images):
        assert all(label in prompt for label in ("Q1", "Q8(b)(ii)")) and images
        marks = [{"key": q.label, "status": "attempted" if q.label in MARKS else "blank",
                  "value": MARKS.get(q.label), "confidence": 0.95} for q in default_pattern()]
        return {"student": {"register_number": {"value": "999900000001", "confidence": 0.9}}, "marks": marks,
                "grand_total": {"value": 41, "confidence": 0.9}}
    monkeypatch.setattr(ai_extraction, "call_gemini", fake)
    app.config.update(AI_MODE="gemini", GEMINI_API_KEY="fake")
    client, csrf = signed_in(app)
    exam = make_exam(app, client, csrf)
    sheet = int(upload(client, csrf, exam, image_bytes(), "front.jpg").location.split("/")[-2])
    client.post(f"/sheets/{sheet}/prepare", data={"_csrf": csrf, "front_page": 1, "rotate": 90, "crop": "null"})
    assert client.post(f"/api/sheets/{sheet}/extract", headers={"X-CSRF-Token": csrf}).get_json()["ok"]
    assert "999900000001" in client.get(f"/sheets/{sheet}/verify").get_data(as_text=True)


def test_import_reject_remove_and_api_failure(app, monkeypatch):
    client, csrf = signed_in(app)
    exam = make_exam(app, client, csrf)
    template = load_workbook(io.BytesIO(client.get("/students/template").data))
    template.active.append(["999900000001", "04", "M.E CSE", 1, 1, "A"])
    template.active.append(["999900000001", "05", "M.E CSE", 1, 1, "A"])
    stream = io.BytesIO()
    template.save(stream)
    stream.seek(0)
    client.post("/students/import", data={"_csrf": csrf, "file": (stream, "s.xlsx")},
                content_type="multipart/form-data")
    sheet = int(upload(client, csrf, exam, image_bytes(), "a.jpg").location.split("/")[-2])
    client.post(f"/sheets/{sheet}/prepare", data={"_csrf": csrf, "front_page": 1})

    def boom(*args):
        raise ai_extraction.ExtractionError("Gemini request failed: quota")
    monkeypatch.setattr(ai_extraction, "call_gemini", boom)
    app.config.update(AI_MODE="gemini", GEMINI_API_KEY="fake")
    reply = client.post(f"/api/sheets/{sheet}/extract", headers={"X-CSRF-Token": csrf})
    assert reply.status_code == 422 and reply.get_json()["manual"]
    assert client.get(f"/sheets/{sheet}/verify").status_code == 200
    client.post(f"/sheets/{sheet}/reject", data={"_csrf": csrf})
    client.post(f"/sheets/{sheet}/delete", data={"_csrf": csrf})
    with app.app_context():
        assert Student.query.count() == 1 and AnswerSheet.query.count() == 0
    client.post(f"/exams/{exam}/delete", data={"_csrf": csrf})
    with app.app_context():
        assert Examination.query.count() == 0


def test_local_mode_never_calls_google(app, monkeypatch):
    def forbidden(*args):
        raise AssertionError("sheet was sent out")
    monkeypatch.setattr(ai_extraction, "call_gemini", forbidden)
    app.config.update(AI_MODE="local", GEMINI_API_KEY="a-key-is-present")
    client, csrf = signed_in(app)
    exam = make_exam(app, client, csrf)
    sheet = int(upload(client, csrf, exam, image_bytes(), "a.jpg").location.split("/")[-2])
    client.post(f"/sheets/{sheet}/prepare", data={"_csrf": csrf, "front_page": 1})
    assert client.post(f"/api/sheets/{sheet}/extract", headers={"X-CSRF-Token": csrf}).get_json()["ok"]
    with app.app_context():
        data = json.loads(db.session.get(AnswerSheet, sheet).extraction_json)
    if SHEET:
        print({k: v["value"] for k, v in data["student"].items()})
        print({k: (v["marks"], v["confidence"]) for k, v in data["marks"].items() if v["status"] != "not_attempted"})
        print(data["main_totals"], data["part_a_total"], data["part_bc_total"], data["grand_total"])
        print(data["grand_total_words"])
        assert data["student"]["subject_code"]["value"] == "24CPPC103"
        assert data["grand_total_words"]["value"] == "FOUR ONE"
