"""Local reader: everything runs on this computer, nothing is sent anywhere.
Each cell is read three ways. Only when all three agree is the value marked as confident."""
import collections
import difflib
import logging
import re
from datetime import date

import cv2
import numpy as np

from .layout import CELLS

_engine = None


def engine():
    global _engine
    if _engine is None:
        from rapidocr import RapidOCR
        logging.getLogger("RapidOCR").setLevel(logging.ERROR)
        _engine = RapidOCR()
    return _engine


def _crop(warped, key, inset=(10, 4)):
    x1, y1, x2, y2 = [v * 2 for v in CELLS[key]]  # the aligned image is double size
    return cv2.cvtColor(warped[y1 + inset[1]:y2 - inset[1], x1 + inset[0]:x2 - inset[0]], cv2.COLOR_BGR2GRAY)


def _mask(gray, edge=14):
    """Handwriting only. Grid lines are erased only near the cell edges, so that upright
    strokes of digits such as 4 and 1 in the middle of a cell are kept."""
    background = cv2.GaussianBlur(cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((31, 31), np.uint8)), (31, 31), 0)
    mask = (cv2.divide(gray, background, scale=235) < 190).astype(np.uint8) * 255
    height, width = mask.shape
    for kernel, vertical in ((np.ones((1, int(width * .7)), np.uint8), False),
                             (np.ones((int(height * .6), 1), np.uint8), True)):
        line = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        near_edge = np.zeros_like(line)
        if vertical:
            near_edge[:, :edge] = near_edge[:, -edge:] = 1
        else:
            near_edge[:edge] = near_edge[-edge:] = 1
        mask[cv2.dilate(line * near_edge, np.ones((5, 5), np.uint8)) > 0] = 0
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    for index in range(1, count):  # drop specks
        if stats[index, cv2.CC_STAT_AREA] < 40:
            mask[labels == index] = 0
    return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))


def _variants(warped, key):
    gray = _crop(warped, key)
    mask = _mask(gray)
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return []
    box = (slice(max(ys.min() - 8, 0), ys.max() + 8), slice(max(xs.min() - 8, 0), xs.max() + 8))
    images = [(255 - mask[box], False), (255 - cv2.dilate(mask, np.ones((3, 3), np.uint8))[box], False),
              (gray[box], True)]
    return [cv2.cvtColor(cv2.copyMakeBorder(image, 20, 20, 30, 30,
                                            cv2.BORDER_REPLICATE if original else cv2.BORDER_CONSTANT, value=255),
                         cv2.COLOR_GRAY2BGR) for image, original in images]


def read_number(warped, key):
    """Returns (digit string or None, confidence). Letters are never converted into digits."""
    reads = []
    for image in _variants(warped, key):
        result = engine()(image, use_det=False, use_cls=False, use_rec=True)
        reads.append(result.txts[0].strip() if result.txts else "")
    digits = collections.Counter(r for r in reads if re.fullmatch(r"\d{1,3}", r))
    if not digits:
        return None, 0.0
    value, votes = digits.most_common(1)[0]
    return value, {3: 0.9, 2: 0.6, 1: 0.35}[votes]


def read_text(warped, key):
    result = engine()(warped[CELLS[key][1] * 2:CELLS[key][3] * 2, CELLS[key][0] * 2:CELLS[key][2] * 2])
    return " ".join(result.txts or [])


WORDS = ("ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE")


def read_total_words(warped):
    """The grand total is written digit by digit, one word per line (FOUR / ONE).
    Returns (words, number as text) or None."""
    mask = _mask(_crop(warped, "grand_total_words"))
    rows = np.where(mask.any(axis=1))[0]
    if len(rows) == 0:
        return None
    found = []
    height = mask.shape[0]
    # read as one line, then as two overlapping halves, and keep the reading with most words
    for bands in ([(0, height)], [(0, int(height * .55)), (int(height * .4), height)]):
        words = []
        for top, bottom in bands:
            image = cv2.cvtColor(255 - mask[top:bottom], cv2.COLOR_GRAY2BGR)
            result = engine()(image, use_det=False, use_cls=False, use_rec=True)
            for token in re.findall(r"[A-Z]+", " ".join(result.txts or []).upper()):
                if close := difflib.get_close_matches(token, WORDS, n=1, cutoff=0.7):
                    words.append(close[0])
        if len(words) > len(found):
            found = words
    if not 1 <= len(found) <= 3:
        return None
    return " ".join(found), str(int("".join(str(WORDS.index(w)) for w in found)))


def match_subject(warped, code, title):
    """True when the handwriting on the subject line resembles the selected exam's subject."""
    squash = lambda text: re.sub(r"[^A-Z0-9]", "", text.upper())
    mask = _mask(_crop(warped, "subject"))
    texts = [read_text(warped, "subject")]
    result = engine()(cv2.cvtColor(255 - mask, cv2.COLOR_GRAY2BGR))
    texts.append(" ".join(result.txts or []))
    for text in map(squash, texts):
        if squash(code) and squash(code) in text:
            return True
        wanted = squash(title)
        blocks = difflib.SequenceMatcher(None, wanted, text, autojunk=False).get_matching_blocks()
        if wanted and sum(b.size for b in blocks if b.size >= 3) / len(wanted) >= 0.65:
            return True
    return False


def read_cat_type(warped):
    """Which of I / II / III has the tick above it."""
    mask = _mask(_crop(warped, "cat_type", (0, 0)))[:52, 360:640]  # strip above the Roman numerals
    ys, xs = np.where(mask)
    if len(xs) < 40:
        return None
    tip = xs[ys >= ys.max() - 4].mean() + 360  # the lowest point of the tick
    positions = {"I": 390, "II": 450, "III": 540}
    roman = min(positions, key=lambda k: abs(positions[k] - tip))
    return f"CAT {roman}" if abs(positions[roman] - tip) < 70 else None


def read_header(warped):
    """Printed-style fields. Lower confidence, so the administrator always checks them."""
    found = {}
    if cat := read_cat_type(warped):
        found["cat_type"] = (cat, 0.6)
    subject = read_text(warped, "subject")
    if code := re.search(r"\d{2}[A-Z]{2,6}\d{3}", subject.upper().replace(" ", "")):
        found["subject_code"] = (code.group(0), 0.6)
        if title := re.sub(r"^[^-–]*[-–]\s*", "", subject).strip(" ."):
            found["subject_title"] = (title, 0.5)
    when = read_text(warped, "date_session").upper()
    if match := re.search(r"(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{2,4})", when):
        day, month, year = map(int, match.groups())
        try:
            found["exam_date"] = (date(year + 2000 if year < 100 else year, month, day).isoformat(), 0.6)
        except ValueError:
            pass
    if session := re.search(r"(FN|AN)\b", when):
        found["session"] = (session.group(1), 0.6)
    branch = read_text(warped, "year_branch_section")
    parts = [p.strip() for p in branch.split("/") if p.strip()]
    if len(parts) >= 2:
        found["year"] = ({"I": "1", "II": "2", "III": "3", "IV": "4"}.get(parts[0].upper(), parts[0]), 0.5)
        found["branch"] = (parts[1], 0.5)
        if len(parts) > 2:
            found["section"] = (parts[2], 0.5)
    return found
