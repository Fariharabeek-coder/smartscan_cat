"""Front-page preprocessing: orientation, perspective, clean-up, grid alignment and cell crops."""
from pathlib import Path

import cv2
import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageEnhance, ImageOps

from .layout import CANVAS, CELLS

Image.MAX_IMAGE_PIXELS = 40_000_000
REFERENCE = Path(__file__).parent / "assets" / "kce_front_reference.png"
MAX_SIDE = 2200
MIN_INLIERS = 30
_reference_features = None


def validate_upload(path, ext):
    """Check that the content really is what the extension says. Returns the page count."""
    with open(path, "rb") as handle:
        head = handle.read(8)
    if ext == "pdf":
        if not head.startswith(b"%PDF"):
            raise ValueError("This file is not a real PDF.")
        try:
            doc = pdfium.PdfDocument(str(path))
            pages = len(doc)
            doc.close()
        except Exception as error:
            raise ValueError("The PDF is damaged or password protected.") from error
        if not 1 <= pages <= 80:
            raise ValueError("The PDF must have between 1 and 80 pages.")
        return pages
    if not (head.startswith(b"\xff\xd8") or head.startswith(b"\x89PNG")):
        raise ValueError("This file is not a real JPG or PNG image.")
    try:
        with Image.open(path) as image:
            image.verify()
    except Exception as error:
        raise ValueError("The image is damaged or too large.") from error
    return 1


def render_pdf_page(pdf_path, page_no, out_path, width=1600):
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        page = doc[page_no - 1]
        scale = min(width / page.get_width(), 4)
        page.render(scale=scale).to_pil().convert("RGB").save(out_path, quality=92)
    finally:
        doc.close()


def apply_edits(src, dst, rotate=0, crop=None, enhance=False):
    """User edits from the preview page. crop = (x, y, w, h) as fractions of the rotated image."""
    with Image.open(src) as raw:
        image = ImageOps.exif_transpose(raw).convert("RGB")
    if rotate % 360:
        image = image.rotate(-(rotate % 360), expand=True)
    if crop:
        x, y, w, h = [min(max(float(v), 0), 1) for v in crop]
        if w > 0.05 and h > 0.05:
            image = image.crop((int(x * image.width), int(y * image.height),
                                int(min(x + w, 1) * image.width), int(min(y + h, 1) * image.height)))
    if enhance:
        image = ImageEnhance.Contrast(ImageOps.autocontrast(image, cutoff=1)).enhance(1.15)
        image = ImageEnhance.Sharpness(image).enhance(1.4)
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    image.save(dst, quality=93)


def flatten_light(gray):
    """Remove shadows and colour cast so paper is near white."""
    background = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((21, 21), np.uint8))
    return cv2.divide(gray, cv2.GaussianBlur(background, (31, 31), 0), scale=235)


def sharpness(gray):
    return float(cv2.Laplacian(cv2.resize(gray, CANVAS), cv2.CV_64F).var())


def _reference():
    global _reference_features
    if _reference_features is None:
        reference = cv2.imread(str(REFERENCE), cv2.IMREAD_GRAYSCALE)
        _reference_features = cv2.SIFT_create(nfeatures=4000).detectAndCompute(reference, None)
    return _reference_features


def align_to_form(image):
    """Match the photo to the blank form. Returns (homography photo->canvas, inlier count) or (None, n).
    Handles any rotation, moderate perspective, scale and lighting."""
    gray = flatten_light(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
    keys, descriptors = cv2.SIFT_create(nfeatures=6000).detectAndCompute(gray, None)
    ref_keys, ref_descriptors = _reference()
    if descriptors is None or len(keys) < MIN_INLIERS:
        return None, 0
    pairs = cv2.BFMatcher(cv2.NORM_L2).knnMatch(descriptors, ref_descriptors, k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.78 * p[1].distance]
    if len(good) < MIN_INLIERS:
        return None, len(good)
    src = np.float32([keys[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
    dst = np.float32([ref_keys[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
    homography, mask = cv2.findHomography(src, dst, cv2.RANSAC, 4.0)
    inliers = int(mask.sum()) if mask is not None else 0
    return (homography, inliers) if inliers >= MIN_INLIERS else (None, inliers)


def find_page(image):
    """Fallback for unknown layouts: warp the largest four-cornered outline (the paper)."""
    scale = 1000 / max(image.shape[:2])
    small = cv2.resize(image, None, fx=scale, fy=scale)
    edges = cv2.Canny(cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0), 50, 150)
    contours, _ = cv2.findContours(cv2.dilate(edges, None), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        quad = cv2.approxPolyDP(contour, 0.02 * cv2.arcLength(contour, True), True)
        if len(quad) == 4 and cv2.contourArea(quad) > 0.4 * small.shape[0] * small.shape[1]:
            points = quad.reshape(4, 2).astype(np.float32) / scale
            total, diff = points.sum(1), points[:, 0] - points[:, 1]
            src = np.float32([points[total.argmin()], points[diff.argmax()],
                              points[total.argmax()], points[diff.argmin()]])
            width = int(max(np.linalg.norm(src[0] - src[1]), np.linalg.norm(src[3] - src[2])))
            height = int(max(np.linalg.norm(src[0] - src[3]), np.linalg.norm(src[1] - src[2])))
            dst = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
            return cv2.warpPerspective(image, cv2.getPerspectiveTransform(src, dst), (width, height))
    return image


def cell_ink(clean, box):
    """Fraction of handwritten-looking pixels inside a cell, ignoring the printed grid lines."""
    x1, y1, x2, y2 = box
    cell = clean[y1 + 6:y2 - 6, x1 + 7:x2 - 7]
    ink = (cell < 185).astype(np.uint8) * 255
    for kernel in ((max(cell.shape[1] * 3 // 4, 1), 1), (1, max(cell.shape[0] * 9 // 10, 1))):
        ink[cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones(kernel[::-1], np.uint8)) > 0] = 0
    ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    return float((ink > 0).mean())


def cell_sheet(warped, keys):
    """One image with every cell crop next to its key, so the model reads cell by cell."""
    tile_w, tile_h, columns = 470, 110, 2
    rows = (len(keys) + columns - 1) // columns
    sheet = np.full((rows * tile_h, columns * tile_w, 3), 255, np.uint8)
    for index, key in enumerate(keys):
        x1, y1, x2, y2 = CELLS[key]
        crop = warped[y1 * 2:y2 * 2, x1 * 2:x2 * 2]
        scale = min((tile_w - 130) / crop.shape[1], (tile_h - 8) / crop.shape[0])
        crop = cv2.resize(crop, None, fx=scale, fy=scale)
        left, top = (index % columns) * tile_w, (index // columns) * tile_h
        sheet[top + 4:top + 4 + crop.shape[0], left + 125:left + 125 + crop.shape[1]] = crop
        cv2.putText(sheet, key, (left + 4, top + tile_h // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1)
        cv2.rectangle(sheet, (left, top), (left + tile_w - 1, top + tile_h - 1), (170, 170, 170), 1)
    return sheet


def process(source, out_path):
    """Run the pipeline. Returns the aligned image, ink levels, highlight regions and notes."""
    image = cv2.imread(str(source))
    if image is None:
        raise ValueError("The image could not be read.")
    notes = []
    homography, inliers = align_to_form(image)
    if homography is None:
        page = find_page(image)
        cv2.imwrite(str(out_path), page)
        notes.append("The KCE front-page grid was not recognised. Retake the photo flat, sharp and with "
                     "the whole page visible, or enter the values by hand.")
        return {"aligned": False, "page": page, "warped": None, "ink": {}, "regions": [], "notes": notes}

    # Double-size canvas keeps handwriting detail. Denoise and local contrast for the reader.
    double = np.diag([2.0, 2.0, 1.0]) @ homography
    size = (CANVAS[0] * 2, CANVAS[1] * 2)
    warped = cv2.warpPerspective(image, double, size, borderValue=(255, 255, 255))
    warped = cv2.fastNlMeansDenoisingColored(warped, None, 3, 3, 7, 15)
    lab = cv2.cvtColor(warped, cv2.COLOR_BGR2LAB)
    lab[:, :, 0] = cv2.createCLAHE(clipLimit=1.6, tileGridSize=(8, 8)).apply(lab[:, :, 0])
    warped = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    cv2.imwrite(str(out_path), warped)

    small = cv2.resize(warped, CANVAS, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    if sharpness(gray) < 60:
        notes.append("The photo looks blurry. Check every value carefully or retake it.")
    clean = flatten_light(gray)
    ink = {key: round(cell_ink(clean, box), 4) for key, box in CELLS.items()}
    regions = [{"key": key, "box": [b[0] / CANVAS[0], b[1] / CANVAS[1],
                                    (b[2] - b[0]) / CANVAS[0], (b[3] - b[1]) / CANVAS[1]]}
               for key, b in CELLS.items()]
    return {"aligned": True, "page": warped, "warped": warped, "ink": ink, "regions": regions,
            "notes": notes, "inliers": inliers}
