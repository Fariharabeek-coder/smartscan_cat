"""Structured extraction with Gemini, plus strict validation of whatever comes back."""
import json
import re
from datetime import datetime

import cv2

from . import image_processing, ocr_service
from .marks_calculation import to_marks

STUDENT_FIELDS = ("register_number", "roll_number", "cat_type", "semester", "year", "branch", "section",
                  "subject_code", "subject_title", "exam_date", "session", "pages_used")
TOTAL_FIELDS = ("part_a_total", "part_bc_total", "grand_total", "grand_total_words")
BLANK_INK, FILLED_INK = 0.012, 0.035


class ExtractionError(Exception):
    pass


def _jpeg(image, max_side=2000):
    scale = min(1, max_side / max(image.shape[:2]))
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale)
    return cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()


def build_prompt(labels):
    return f"""You are reading the front page of a Kings College of Engineering CAT answer booklet.
Image 1 is the whole page. Image 2 (if present) shows single cells, each labelled with its key; trust the
label to decide which question a value belongs to.

Rules:
- Report only what is visibly written. If you cannot read something use null. Never guess or calculate.
- Register number: read the 12 boxes one digit at a time. Use "?" for a digit you cannot read.
- CAT type: the Roman numeral (I, II or III) that has a tick.
- "Year / Branch / Section" holds e.g. "I / M.E CSE". Section is null if not written.
- Date is day/month/year. Return it as YYYY-MM-DD.
- Marks are usually handwritten in red. A tick in a tick column means attempted.
- For every question key return status "attempted", "blank" (cell empty) or "unreadable".
- Copy handwritten totals exactly as written even if the arithmetic looks wrong.
- Ignore signatures and names of the student, invigilator and examiner.
- confidence is your own honest estimate from 0 to 1.

Question keys: {", ".join(labels)}

Return only JSON:
{{"student": {{{", ".join(f'"{f}": {{"value": null, "confidence": 0}}' for f in STUDENT_FIELDS)}}},
"marks": [{{"key": "Q1", "status": "blank", "value": null, "ticked": false, "confidence": 0}}],
"main_totals": [{{"question": 6, "value": null, "confidence": 0}}],
{", ".join(f'"{f}": {{"value": null, "confidence": 0}}' for f in TOTAL_FIELDS)}}}"""


def call_gemini(api_key, model, prompt, images):
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=90_000))
        parts = [prompt] + [types.Part.from_bytes(data=i, mime_type="image/jpeg") for i in images]
        response = client.models.generate_content(
            model=model, contents=parts,
            config=types.GenerateContentConfig(response_mime_type="application/json"))
        text = (response.text or "").strip()
    except Exception as error:
        message = str(error).replace(api_key, "***")[:300]
        raise ExtractionError(f"Gemini request failed: {message}") from error
    try:
        return json.loads(re.sub(r"^```(?:json)?|```$", "", text).strip())
    except json.JSONDecodeError as error:
        raise ExtractionError("Gemini did not return valid JSON. Reprocess the image.") from error


def _confidence(value):
    try:
        return round(min(max(float(value), 0.0), 1.0), 2)
    except (TypeError, ValueError):
        return 0.0


def _field(raw):
    raw = raw if isinstance(raw, dict) else {}
    value = raw.get("value")
    value = None if value is None or str(value).strip() == "" else str(value).strip()[:150]
    return {"value": value, "confidence": _confidence(raw.get("confidence")) if value else 0.0}


def _clean_student(field, item):
    value = item["value"]
    if value is None:
        return item
    if field == "register_number":
        value = re.sub(r"[\s-]", "", value)
        if not re.fullmatch(r"\d{12}", value):
            item["confidence"] = min(item["confidence"], 0.3)
    elif field == "cat_type":
        roman = re.sub(r"(CAT|TEST|[\s-])", "", value.upper())
        value = f"CAT {roman}" if roman in ("I", "II", "III") else None
    elif field == "session":
        value = value.upper() if value.upper() in ("FN", "AN") else None
    elif field == "exam_date":
        try:
            value = datetime.strptime(value, "%Y-%m-%d").date().isoformat()
        except ValueError:
            item["confidence"] = min(item["confidence"], 0.3)
    return {"value": value, "confidence": item["confidence"] if value else 0.0}


def validate(raw, questions):
    """Turn untrusted model output into the exact structure the app stores."""
    if not isinstance(raw, dict):
        raise ExtractionError("The extraction result has the wrong structure.")
    student = raw.get("student") if isinstance(raw.get("student"), dict) else {}
    result = {"student": {f: _clean_student(f, _field(student.get(f))) for f in STUDENT_FIELDS}}
    found = {str(m.get("key")): m for m in raw.get("marks") or [] if isinstance(m, dict)}
    result["marks"] = {}
    for q in questions:
        item = found.get(q.label, {})
        status, number = item.get("status"), to_marks(item.get("value"))
        confidence = _confidence(item.get("confidence"))
        if status == "blank" and number is None and not item.get("ticked"):
            entry = ("not_attempted", None, confidence)
        elif status == "attempted" and number is not None and 0 <= number <= q.max_marks:
            entry = ("attempted", str(number), confidence)
        else:  # missing, ticked but empty, out of range or unreadable: never zero
            entry = ("unreadable", None, 0.0)
        result["marks"][q.label] = dict(zip(("status", "marks", "confidence"), entry))
    for f in TOTAL_FIELDS:
        result[f] = _field(raw.get(f))
    result["main_totals"] = {}
    for item in raw.get("main_totals") or []:
        if isinstance(item, dict) and to_marks(item.get("value")) is not None:
            result["main_totals"][str(item.get("question"))] = str(to_marks(item.get("value")))
    return result


def cross_check(result, ink):
    """Compare the model with the pixels in each cell and lower confidence when they disagree."""
    for label, entry in result["marks"].items():
        if label not in ink:
            continue
        if entry["status"] == "attempted" and ink[label] < BLANK_INK:
            entry["confidence"] = min(entry["confidence"], 0.3)
            entry["note"] = "A value was reported but the cell looks empty."
        elif entry["status"] == "not_attempted" and ink[label] > FILLED_INK:
            entry.update(status="unreadable", confidence=0.0, note="The cell has writing that was not read.")


def local_result(questions, ink, warped, subject=None):
    """Read on this computer. Blank cells come from the pixels, values from the local recogniser."""
    result = validate({}, questions)
    if warped is None:
        return result
    for q in questions:
        if q.label not in ink:
            continue
        if ink[q.label] < BLANK_INK:
            result["marks"][q.label] = {"status": "not_attempted", "marks": None, "confidence": 0.85}
            continue
        value, confidence = ocr_service.read_number(warped, q.label)
        if value is not None and 0 <= int(value) <= q.max_marks:
            result["marks"][q.label] = {"status": "attempted", "marks": value, "confidence": confidence}

    student = result["student"]

    def put(field, value, confidence):
        student[field] = _clean_student(field, {"value": value, "confidence": confidence})

    digits = [ocr_service.read_number(warped, f"reg_{i}") for i in range(1, 13)]
    if any(v for v, _ in digits):
        put("register_number", "".join(v if v and len(v) == 1 else "?" for v, _ in digits),
            min(c if v and len(v) == 1 else 0.0 for v, c in digits))
    for field in ("roll_number", "pages_used"):
        value, confidence = ocr_service.read_number(warped, field)
        if value:
            put(field, value, confidence)
    for field, (value, confidence) in ocr_service.read_header(warped).items():
        put(field, value, confidence)
    if subject and ocr_service.match_subject(warped, *subject):
        put("subject_code", subject[0], 0.8)
        put("subject_title", subject[1], 0.8)
    if words := ocr_service.read_total_words(warped):
        result["grand_total_words"] = {"value": words[0], "confidence": 0.8}
    for key in ("part_a_total", "part_bc_total", "grand_total"):
        value, confidence = ocr_service.read_number(warped, key)
        if value:
            result[key] = {"value": value, "confidence": confidence}
    if not result["grand_total"]["value"] and words:
        result["grand_total"] = {"value": words[1], "confidence": 0.8}
    for main in {q.main_no for q in questions if q.part == "BC"}:
        if f"main_total_{main}" in ink and ink[f"main_total_{main}"] >= BLANK_INK:
            value, confidence = ocr_service.read_number(warped, f"main_total_{main}")
            # only confident totals are compared, so a misread does not raise a false warning
            if value and confidence >= 0.9:
                result["main_totals"][str(main)] = value
    return result


def extract(processed, questions, config, subject=None):
    """processed: output of image_processing.process. Returns (result, engine name, notes)."""
    labels = [q.label for q in questions]
    warped, ink, notes = processed["warped"], processed["ink"], list(processed["notes"])
    if config.get("AI_MODE") == "gemini" and config.get("GEMINI_API_KEY"):
        images = [_jpeg(processed["page"])]
        if warped is not None:
            keys = [f"reg_{i}" for i in range(1, 13)] + [k for k in labels if k in ink] + [
                k for k in ink if k.startswith("main_total") or k in TOTAL_FIELDS]
            images.append(_jpeg(image_processing.cell_sheet(warped, keys), 3000))
        raw = call_gemini(config["GEMINI_API_KEY"], config["GEMINI_MODEL"], build_prompt(labels), images)
        result, engine = validate(raw, questions), config["GEMINI_MODEL"]
        cross_check(result, ink)
    else:
        notes.append("Read on this computer only. Handwriting can be misread: check every value against the image.")
        try:
            result = local_result(questions, ink, warped, subject)
        except ImportError:
            result = validate({}, questions)
            notes.append("The local reader is not installed. Run: pip install -r requirements.txt")
        engine = "local"
    missing = [q.label for q in questions if warped is not None and q.label not in ink]
    if missing:
        notes.append("These questions have no cell on the printed form: " + ", ".join(missing))
    result.update(notes=notes, regions=processed["regions"])
    return result, engine, notes
