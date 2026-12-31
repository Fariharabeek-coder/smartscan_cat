"""All totals are computed here, on the server. The browser only displays them."""
from decimal import Decimal, InvalidOperation

STATUSES = ("attempted", "not_attempted", "unreadable")


def to_marks(value):
    """Decimal for a clean number, otherwise None. Blank is never turned into zero."""
    if value is None or str(value).strip() == "":
        return None
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def max_total(questions, either_or):
    total = sum((q.max_marks for q in questions if q.part == "A"), Decimal(0))
    mains = {}
    for q in questions:
        if q.part == "BC":
            subs = mains.setdefault(q.main_no, {})
            # (i) and (ii) share the sub-question's maximum, so it counts once
            subs[q.sub_label] = max(subs.get(q.sub_label, Decimal(0)), Decimal(str(q.max_marks)))
    for subs in mains.values():
        total += max(subs.values()) if either_or else sum(subs.values())
    return total


def calculate(questions, values, either_or=True, written=None):
    """values: {question label: {"status": str, "marks": str|number|None}}.
    Returns totals, blocking errors, and warnings that need an explicit acknowledgement."""
    errors, warnings, rows = [], [], []
    part_a = part_bc = Decimal(0)
    mains, chosen = {}, {}
    for q in questions:
        item = values.get(q.label) or {}
        status = item.get("status") if item.get("status") in STATUSES else "unreadable"
        marks = to_marks(item.get("marks"))
        if status == "unreadable":
            errors.append(f"{q.label}: unreadable. Enter the mark or set 'Not attempted'.")
            marks = None
        elif status == "not_attempted":
            if marks is not None:
                errors.append(f"{q.label}: has a mark but is set to 'Not attempted'.")
            marks = None
        elif marks is None:
            errors.append(f"{q.label}: attempted but no valid mark entered.")
        elif marks < 0 or marks > q.max_marks:
            errors.append(f"{q.label}: {marks} is outside 0 to {q.max_marks}.")
            marks = None
        elif marks * 2 != int(marks * 2):
            errors.append(f"{q.label}: use whole or half marks only.")
            marks = None
        if marks is not None:
            if q.part == "A":
                part_a += marks
            else:
                part_bc += marks
                mains[q.main_no] = mains.get(q.main_no, Decimal(0)) + marks
                chosen.setdefault(q.main_no, set()).add(q.sub_label)
        rows.append({"question": q, "status": status, "marks": marks})
    shared = {}
    for row in rows:
        q = row["question"]
        if q.part == "BC" and row["marks"] is not None:
            total_so_far, limit = shared.get((q.main_no, q.sub_label), (Decimal(0), q.max_marks))
            shared[(q.main_no, q.sub_label)] = (total_so_far + row["marks"], max(limit, q.max_marks))
    for (main_no, sub_label), (got, limit) in shared.items():
        if got > limit:
            errors.append(f"Q{main_no}({sub_label}): (i) + (ii) is {got}, more than the maximum {limit}.")
    if either_or:
        for main_no, subs in chosen.items():
            if len(subs) > 1:
                errors.append(f"Q{main_no}: marks in both (a) and (b) of an either/or question.")

    total, maximum = part_a + part_bc, max_total(questions, either_or)
    written = written or {}

    def compare(label, written_value, calculated):
        number = to_marks(written_value)
        if number is not None and number != calculated:
            warnings.append(f"{label}: sheet shows {number}, calculated {calculated}.")

    compare("Part A total", written.get("part_a_total"), part_a)
    compare("Part B & C total", written.get("part_bc_total"), part_bc)
    compare("Grand Total", written.get("grand_total"), total)
    for main_no, value in (written.get("main_totals") or {}).items():
        compare(f"Q{main_no} total", value, mains.get(int(main_no), Decimal(0)))

    percentage = (total * 100 / maximum).quantize(Decimal("0.01")) if maximum else Decimal(0)
    return {"rows": rows, "part_a": part_a, "part_bc": part_bc, "total": total, "max": maximum,
            "percentage": percentage, "mains": mains, "errors": errors, "warnings": warnings}


def summary_json(result):
    return {"part_a": str(result["part_a"]), "part_bc": str(result["part_bc"]), "total": str(result["total"]),
            "max": str(result["max"]), "percentage": str(result["percentage"]),
            "mains": {str(k): str(v) for k, v in result["mains"].items()},
            "errors": result["errors"], "warnings": result["warnings"]}
