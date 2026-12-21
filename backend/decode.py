"""Executed only in the restricted parser or on synthetic test fixtures."""

import base64
import io
import json
import math
import re
from pathlib import Path
from typing import Any

import pdfplumber
import pypdfium2 as pdfium
import tesserocr
from PIL import Image, ImageFilter, ImageOps

Image.MAX_IMAGE_PIXELS = 20_000_000


def column_text(line: dict[str, Any]) -> str:
    """Preserve wide PDF column gaps for dash labels flattened onto one line."""
    text: str = line["text"]
    chars = line["chars"]
    if any(c["fontname"].endswith("ZapfDingbats") for c in chars):
        # Keep readable runs separate when the embedded font only contains placeholders.
        output = []
        end = None
        for c in chars:
            if c["fontname"].endswith("ZapfDingbats"):
                output.append(" ")
                continue
            if end is not None and c["x0"] - end > 2:
                output.append(" ")
            output.append(c["text"])
            end = c["x1"]
        return " ".join("".join(output).split())

    compact = text.replace(" ", "")
    if len(chars) != len(compact) or "".join(c["text"] for c in chars) != compact:
        return text
    output = list(text)
    for i, match in enumerate(re.finditer(r"\S", text)):
        pos = match.start()
        if (
            i
            and text[pos - 1] == " "
            and chars[i]["x0"] - chars[i - 1]["x1"] >= (36 if " - " in text else 10)
        ):
            output[pos - 1] = "\t"
    return "".join(output)


def ocr_image(im: Image.Image) -> Image.Image:
    """Scale only the OCR copy. Leave geometry and original evidence intact."""
    if im.width >= 1100 or im.width * im.height > 1_500_000:
        return im
    gray = im.convert("L")
    histogram = gray.histogram()
    pixels = im.width * im.height
    faint = sum(histogram[:140]) * 100 < pixels
    small = im.width < 750 and sum(histogram[220:]) * 2 > pixels
    if faint:
        gray = ImageOps.autocontrast(gray, cutoff=(1, 1))
    scale = 3 if faint or small else 2
    enlarged = gray.resize(
        (im.width * scale, im.height * scale), Image.Resampling.LANCZOS
    )
    if small and not faint:
        # Reduce compression speckles and increase edge contrast on light paper.
        return enlarged.filter(ImageFilter.GaussianBlur(scale * 0.35)).point(
            lambda x: max(0, min(255, (x - 180) * 5 + 128))
        )
    return enlarged


def correction_angle(image: Image.Image) -> float:
    """Look for evenly horizontal lines of ink on a bounded thumbnail."""
    if image.mode != "L" or image.width > 3300 or image.height > 4800:
        return 0.0
    probe = image.copy()
    probe.thumbnail((540, 720))
    mask = probe.point(lambda value: 255 if value < 155 else 0)

    def score(degrees: float) -> int:
        rotated = mask.rotate(degrees, expand=True)
        rows = rotated.resize((1, rotated.height), Image.Resampling.BOX)
        return sum(v * v for v in rows.tobytes()) * rotated.width**2

    baseline = score(0)
    angle = max((n / 2 for n in range(-10, 11)), key=score)
    return angle if score(angle) > baseline * 1.2 else 0.0


def source_box(
    coords: tuple[int, int, int, int],
    before: tuple[int, int],
    after: tuple[int, int],
    angle: float,
) -> list[float]:
    """Invert Pillow's centre rotation and expansion for the original preview."""
    if not angle:
        return [n / before[i % 2] for i, n in enumerate(coords)]
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    points = []
    for x in coords[::2]:
        for y in coords[1::2]:
            dx, dy = x - after[0] / 2, y - after[1] / 2
            points.append(
                (
                    0.5 + (dx * c - dy * s) / before[0],
                    0.5 + (dx * s + dy * c) / before[1],
                )
            )
    xs, ys = zip(*points, strict=True)
    return [max(0.0, min(xs)), max(0.0, min(ys)), min(1.0, max(xs)), min(1.0, max(ys))]


def retry_identifier(im: Image.Image, lines: list[dict[str, Any]]) -> None:
    """Retry tiny GSTIN labels on full-size scans. Never substitute digits by pattern."""
    candidates = [
        line for line in lines[:30] if re.match(r"GS\s*TIN", line["text"], re.I)
    ]
    if not candidates:
        return
    with tesserocr.PyTessBaseAPI(
        path=str(Path(__file__).parent), lang="eng", psm=tesserocr.PSM.SINGLE_LINE
    ) as api:
        for line in candidates[:4]:
            a, b, x, y = line["box"]
            height = round((y - b) * im.height)
            if not 5 <= height <= 24 or im.width > 4000:
                continue
            # Preserve the rest of a two-column line verbatim.
            suffix = re.search(
                r"\s+(?:Invoice|PO)\s+(?:No\.?|Number)\s*:.*", line["text"], re.I
            )
            end = min(x, 0.5) if suffix and a < 0.4 else x
            if end <= a:
                continue
            crop = im.crop(
                (
                    max(0, round(a * im.width) - 8),
                    max(0, round(b * im.height) - 6),
                    round(end * im.width) + 8,
                    round(y * im.height) + 6,
                )
            )
            readings = []
            for scale in (2, 3, 4):
                api.SetImage(
                    crop.resize(
                        (crop.width * scale, crop.height * scale),
                        Image.Resampling.LANCZOS,
                    )
                )
                value = api.GetUTF8Text().strip()
                if re.fullmatch(r"GSTIN:\s*[0-9A-Z]{15}", value):
                    if value in readings:
                        line["text"] = value + (suffix.group() if suffix else "")
                        break
                    readings.append(value)


def page_data(
    im: Image.Image, lines: list[dict[str, Any]], *, mixed: bool = False
) -> dict[str, Any]:
    if not lines:
        with tesserocr.PyTessBaseAPI(
            path=str(Path(__file__).parent), lang="eng", psm=tesserocr.PSM.SINGLE_BLOCK
        ) as ocr:
            prepared = ocr_image(im)
            before = prepared.size
            angle = correction_angle(prepared) if prepared is not im else 0.0
            if angle:
                prepared = prepared.rotate(
                    angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255
                )
            ocr.SetImage(prepared)
            ocr.Recognize()
            it = ocr.GetIterator()
            if it:
                level = tesserocr.RIL.TEXTLINE
                for row in tesserocr.iterate_level(it, level):
                    if len(lines) >= 500:
                        raise ValueError("OCR page exceeds the line limit")
                    coords = row.BoundingBox(level)
                    if coords:
                        lines.append(
                            {
                                "text": row.GetUTF8Text(level),
                                "box": source_box(coords, before, prepared.size, angle),
                                "source": "ocr",
                            }
                        )
        if prepared is im:
            retry_identifier(im, lines)
    if len(lines) > 500 or any(len(line["text"]) > 500 for line in lines):
        raise ValueError("Page exceeds text limits")
    im.thumbnail((1280, 1800))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return {
        "image": base64.b64encode(buf.getvalue()).decode(),
        "lines": lines,
        "mixed": mixed,
    }


def parse(data: bytes) -> bytes:
    output = []
    if data.startswith(b"%PDF-"):
        if b"/Encrypt" in data or b"%%EOF" not in data[-1024:]:
            raise ValueError("Protected or incomplete PDF")
        with pdfium.PdfDocument(data) as doc:
            if not 1 <= len(doc) <= 20:
                raise ValueError("Page count")
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                if len(pdf.pages) != len(doc):
                    raise ValueError("Inconsistent PDF page count")
                for i, src in enumerate(pdf.pages):
                    page = doc[i]
                    width, height = page.get_size()
                    if (
                        not min(width, height) > 0
                        or max(width, height) > 3600
                        or width * height * 4 > 20_000_000
                    ):
                        raise ValueError("Page size")
                    lines = []
                    for line in src.extract_text_lines()[:501]:
                        bounds = [
                            line["x0"] / src.width,
                            line["top"] / src.height,
                            line["x1"] / src.width,
                            line["bottom"] / src.height,
                        ]
                        if not all(math.isfinite(v) for v in bounds):
                            raise ValueError("Invalid PDF coordinates")
                        box = [max(0.0, min(1.0, v)) for v in bounds]
                        if box[0] >= box[2] or box[1] >= box[3]:
                            raise ValueError("Text outside the visible page")
                        lines.append(
                            {
                                "text": column_text(line),
                                "source": "native",
                                "box": box,
                                "clipped": box != bounds,
                                "unreadable": any(
                                    c["fontname"].endswith("ZapfDingbats")
                                    for c in line["chars"]
                                ),
                            }
                        )
                    output.append(
                        page_data(
                            page.render(scale=2).to_pil().convert("RGB"),
                            lines,
                            mixed=bool(lines and src.images),
                        )
                    )
                    src.close()
                    page.close()
    else:
        with Image.open(io.BytesIO(data), formats=["PNG", "JPEG"]) as im:
            if im.width * im.height > 20_000_000 or getattr(im, "n_frames", 1) != 1:
                raise ValueError("Image size")
            im.verify()
        with Image.open(io.BytesIO(data), formats=["PNG", "JPEG"]) as raw:
            raster = ImageOps.exif_transpose(raw).convert("RGB")
            raster.info.clear()
            output.append(page_data(raster, []))
    if not output:
        raise ValueError("Empty")
    return json.dumps(output, allow_nan=False).encode()
